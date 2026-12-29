from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.approvals.rules import load_rules, route_approval
from src.pricing.service import price_draft
from src.quotes.schemas import DraftIn, DraftLineIn
from src.sap.client import SapWriteDisabled, parse_approvers, submit_quote

RULES = load_rules()
TODAY = date(2026, 10, 12)


def _draft(discount: str, part: str = "P1") -> DraftIn:
    return DraftIn(
        draft_id="DQ-1",
        rfq_id="RFQ-1",
        customer_id="C1",
        created_at=datetime.fromisoformat("2026-10-12T08:00:00-05:00"),
        prepared_by="S01",
        proposed_discount_pct=Decimal(discount),
        lines=[
            DraftLineIn(
                line=1,
                part_number=part,
                description="bearing",
                quantity=1,
                unit="EA",
                extraction_confidence=0.97,
            )
        ],
    )


def test_expired_contract_uses_list_price_and_flags_the_line() -> None:
    product = SimpleNamespace(list_price=Decimal("10.00"))
    expired = SimpleNamespace(
        contract_price=Decimal("6.00"),
        valid_from=date(2025, 1, 1),
        valid_to=date(2025, 12, 31),
    )
    priced = price_draft(
        _draft("10"),
        {"P1": product},
        {("C1", "P1"): [expired]},
        TODAY,
        RULES,
    )
    assert priced.lines[0].price_source == "list"
    assert priced.lines[0].unit_price == Decimal("10.00")
    assert priced.net_total == Decimal("9.00")
    assert priced.effective_discount_pct == Decimal("10.00")
    assert any("expired" in flag.reason for flag in priced.flags)


def test_contract_below_list_raises_the_approval_tier() -> None:
    product = SimpleNamespace(list_price=Decimal("100.00"))
    contract = SimpleNamespace(
        contract_price=Decimal("80.00"),
        valid_from=date(2026, 1, 1),
        valid_to=date(2026, 12, 31),
    )
    priced = price_draft(
        _draft("10"),
        {"P1": product},
        {("C1", "P1"): [contract]},
        TODAY,
        RULES,
    )
    assert priced.net_total == Decimal("72.00")
    assert priced.list_total == Decimal("100.00")
    assert priced.effective_discount_pct == Decimal("28.00")

    approvers = parse_approvers(Path("data-pack_platform/reporting_db/approvers.csv"))
    decision = route_approval(
        effective_discount=priced.effective_discount_pct,
        net_total=priced.net_total,
        region="West",
        approvers=approvers,
        today=TODAY,
        rules=RULES,
    )
    assert decision.approver_id == "U05"


def test_low_confidence_is_flagged() -> None:
    draft = _draft("0")
    draft.lines[0].extraction_confidence = 0.62
    priced = price_draft(draft, {"P1": SimpleNamespace(list_price=Decimal("10"))}, {}, TODAY, RULES)
    assert priced.flags[0].line == 1
    assert priced.flags[0].reason == "extraction confidence 0.62"


def test_sap_submit_is_refused() -> None:
    with pytest.raises(SapWriteDisabled):
        submit_quote({"draft_id": "DQ-1"})
