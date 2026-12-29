from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from src.approvals.rules import ApprovalRules
from src.quotes.schemas import DraftIn, SpecialistFlag

TWOPLACES = Decimal("0.01")


def money(value: Decimal) -> Decimal:
    return value.quantize(TWOPLACES, rounding=ROUND_HALF_UP)


@dataclass
class PricedLine:
    line: int
    part_number: str
    description: str
    quantity: int
    unit: str
    extraction_confidence: float
    list_price: Decimal | None
    unit_price: Decimal | None
    price_source: str
    extended_net: Decimal
    extended_list: Decimal


@dataclass
class PricedDraft:
    net_total: Decimal
    list_total: Decimal
    effective_discount_pct: Decimal
    lines: list[PricedLine]
    flags: list[SpecialistFlag]


def price_draft(
    draft: DraftIn,
    products: dict[str, object],
    contracts: dict[tuple[str, str], list[object]],
    today: date,
    rules: ApprovalRules,
) -> PricedDraft:
    """Price each line from a valid contract or the list price, then apply the proposed discount.

    Effective discount is 1 - (net total / list total), not the proposed percent.
    A contract below list therefore raises the approval tier.
    """
    factor = Decimal(1) - (Decimal(draft.proposed_discount_pct) / Decimal(100))
    net_total = Decimal("0")
    list_total = Decimal("0")
    flags: list[SpecialistFlag] = []
    priced_lines: list[PricedLine] = []
    threshold = Decimal(rules.confidence_threshold)

    for line in draft.lines:
        product = products.get(line.part_number)
        confidence = Decimal(str(line.extraction_confidence))
        if confidence < threshold:
            flags.append(
                SpecialistFlag(
                    line=line.line,
                    reason=f"extraction confidence {line.extraction_confidence:.2f}",
                )
            )
        if product is None:
            flags.append(
                SpecialistFlag(line=line.line, reason="part not found in reporting database")
            )
            priced_lines.append(
                PricedLine(
                    line=line.line,
                    part_number=line.part_number,
                    description=line.description,
                    quantity=line.quantity,
                    unit=line.unit,
                    extraction_confidence=line.extraction_confidence,
                    list_price=None,
                    unit_price=None,
                    price_source="missing",
                    extended_net=Decimal("0.00"),
                    extended_list=Decimal("0.00"),
                )
            )
            continue

        list_price = Decimal(str(product.list_price))  # type: ignore[attr-defined]
        unit_price = list_price
        price_source = "list"
        rows = contracts.get((draft.customer_id, line.part_number), [])
        valid = [
            row
            for row in rows
            if row.valid_from <= today <= row.valid_to  # type: ignore[attr-defined]
        ]
        if valid:
            chosen = max(valid, key=lambda row: row.valid_from)  # type: ignore[attr-defined]
            unit_price = Decimal(str(chosen.contract_price))
            price_source = "contract"
        elif rows:
            flags.append(
                SpecialistFlag(line=line.line, reason="contract price expired; list price used")
            )

        extended_list = money(list_price * line.quantity)
        extended_net = money(unit_price * line.quantity * factor)
        net_total += extended_net
        list_total += extended_list
        priced_lines.append(
            PricedLine(
                line=line.line,
                part_number=line.part_number,
                description=line.description,
                quantity=line.quantity,
                unit=line.unit,
                extraction_confidence=line.extraction_confidence,
                list_price=list_price,
                unit_price=unit_price,
                price_source=price_source,
                extended_net=extended_net,
                extended_list=extended_list,
            )
        )

    net_total = money(net_total)
    list_total = money(list_total)
    if list_total == 0:
        effective = Decimal("0.00")
        flags.append(
            SpecialistFlag(
                line=None, reason="list total is zero; effective discount could not be computed"
            )
        )
    else:
        effective = money((Decimal(1) - (net_total / list_total)) * Decimal(100))

    return PricedDraft(
        net_total=net_total,
        list_total=list_total,
        effective_discount_pct=effective,
        lines=priced_lines,
        flags=flags,
    )
