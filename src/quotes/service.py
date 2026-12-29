import json
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.approvals.rules import ApprovalRules, load_rules, route_approval
from src.audit.service import record_audit
from src.config import settings
from src.pricing.service import price_draft
from src.quotes.constants import ApproverRole, RoutingStatus, WorkflowStatus
from src.quotes.models import ApprovalDecision, Quote, QuoteLine
from src.quotes.schemas import (
    DraftIn,
    DraftLineIn,
    QuoteDetail,
    QuoteLineOut,
    QuoteSummary,
    RoutingResult,
    SpecialistFlag,
)
from src.reporting.models import Approver, ContractPrice, Customer, Product, ReportingExport
from src.stock.client import StockSnapshot

StockFetcher = Callable[[list[str]], Awaitable[StockSnapshot]]


def line_signature(lines: list[DraftLineIn]) -> str:
    payload = sorted((line.part_number, line.quantity, line.unit) for line in lines)
    return json.dumps(payload, separators=(",", ":"))


def load_drafts(path: Path | None = None) -> list[DraftIn]:
    drafts_path = path or Path(settings.DRAFTS_PATH)
    raw = json.loads(drafts_path.read_text())
    return [DraftIn.model_validate(item) for item in raw["drafts"]]


def write_routing_results(results: list[RoutingResult], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [item.model_dump(mode="json") for item in results]
    path.write_text(json.dumps(payload, indent=2) + "\n")


def _stock_flags(
    snapshot: StockSnapshot,
    lines: list[DraftLineIn],
    now: datetime,
    rules: ApprovalRules,
) -> list[SpecialistFlag]:
    if snapshot.unavailable:
        return [SpecialistFlag(line=None, reason="stock unavailable after retries")]
    flags: list[SpecialistFlag] = []
    stale_after = timedelta(hours=rules.stock_stale_hours)
    missing = set(snapshot.not_found)
    for line in lines:
        item = snapshot.items.get(line.part_number)
        if line.part_number in missing or item is None:
            flags.append(SpecialistFlag(line=line.line, reason="part not found in stock API"))
            continue
        quantities = list(item.warehouses.values())
        if not quantities or all(qty == 0 for qty in quantities):
            flags.append(SpecialistFlag(line=line.line, reason="out of stock in all warehouses"))
        if now - item.as_of > stale_after:
            flags.append(
                SpecialistFlag(
                    line=line.line,
                    reason=f"stock reading older than {rules.stock_stale_hours} hours",
                )
            )
    return flags


def _to_summary(quote: Quote) -> QuoteSummary:
    return QuoteSummary(
        draft_id=quote.draft_id,
        rfq_id=quote.rfq_id,
        customer_id=quote.customer_id,
        status=quote.status,
        workflow_status=quote.workflow_status,
        net_total=quote.net_total,
        effective_discount_pct=quote.effective_discount_pct,
        approver_id=quote.approver_id,
        duplicate_of=quote.duplicate_of,
        created_at=quote.created_at,
    )


def _to_detail(quote: Quote, lines: list[QuoteLine]) -> QuoteDetail:
    summary = _to_summary(quote)
    return QuoteDetail(
        **summary.model_dump(),
        list_total=quote.list_total,
        prepared_by=quote.prepared_by,
        proposed_discount_pct=quote.proposed_discount_pct,
        specialist_review_flags=[
            SpecialistFlag.model_validate(flag) for flag in quote.specialist_review_flags
        ],
        lines=[
            QuoteLineOut(
                line=item.line,
                part_number=item.part_number,
                description=item.description,
                quantity=item.quantity,
                unit=item.unit,
                extraction_confidence=item.extraction_confidence,
                list_price=item.list_price,
                unit_price=item.unit_price,
                price_source=item.price_source,
                extended_net=item.extended_net,
                extended_list=item.extended_list,
            )
            for item in sorted(lines, key=lambda item: item.line)
        ],
    )


async def _delete_batch(session: AsyncSession, draft_ids: list[str]) -> None:
    existing = (await session.scalars(select(Quote).where(Quote.draft_id.in_(draft_ids)))).all()
    quote_ids = [quote.id for quote in existing]
    if not quote_ids:
        return
    await session.execute(delete(ApprovalDecision).where(ApprovalDecision.quote_id.in_(quote_ids)))
    await session.execute(delete(QuoteLine).where(QuoteLine.quote_id.in_(quote_ids)))
    await session.execute(delete(Quote).where(Quote.id.in_(quote_ids)))
    await session.flush()


async def _find_original(
    session: AsyncSession,
    draft: DraftIn,
    signature: str,
    now: datetime,
    rules: ApprovalRules,
) -> Quote | None:
    window_start = now - timedelta(hours=rules.duplicate_window_hours)
    return await session.scalar(
        select(Quote)
        .where(
            Quote.rfq_id == draft.rfq_id,
            Quote.line_signature == signature,
            Quote.draft_id != draft.draft_id,
            Quote.created_at >= window_start,
            Quote.created_at < draft.created_at,
        )
        .order_by(Quote.created_at)
    )


async def process_drafts(
    session: AsyncSession,
    drafts: list[DraftIn],
    *,
    fetch_stock: StockFetcher,
    now: datetime | None = None,
    output_path: Path | None = None,
) -> list[RoutingResult]:
    rules = load_rules()
    clock = now or settings.reference_now()
    export = await session.scalar(select(ReportingExport).limit(1))
    if export is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Reporting snapshot is not loaded",
        )
    reporting_stale = clock - export.exported_at > timedelta(hours=rules.reporting_stale_hours)

    products = {item.part_number: item for item in (await session.scalars(select(Product))).all()}
    customers = {item.customer_id: item for item in (await session.scalars(select(Customer))).all()}
    contract_rows = (await session.scalars(select(ContractPrice))).all()
    contracts: dict[tuple[str, str], list[ContractPrice]] = {}
    for row in contract_rows:
        contracts.setdefault((row.customer_id, row.part_number), []).append(row)
    approvers = list((await session.scalars(select(Approver))).all())

    await _delete_batch(session, [draft.draft_id for draft in drafts])

    results: list[RoutingResult] = []
    for draft in drafts:
        customer = customers.get(draft.customer_id)
        priced = price_draft(draft, products, contracts, clock.date(), rules)
        flags = list(priced.flags)
        if customer is None:
            flags.append(
                SpecialistFlag(line=None, reason="customer not found in reporting database")
            )
        if reporting_stale:
            flags.append(
                SpecialistFlag(
                    line=None,
                    reason=(
                        f"reporting database export older than {rules.reporting_stale_hours} hours"
                    ),
                )
            )

        signature = line_signature(draft.lines)
        original = await _find_original(session, draft, signature, clock, rules)
        if original is not None:
            routing_status = RoutingStatus.DUPLICATE
            approver_id = None
            workflow = WorkflowStatus.DUPLICATE
            duplicate_of = original.draft_id
        else:
            snapshot = await fetch_stock([line.part_number for line in draft.lines])
            flags.extend(_stock_flags(snapshot, draft.lines, clock, rules))
            decision = route_approval(
                effective_discount=priced.effective_discount_pct,
                net_total=priced.net_total,
                region=customer.region if customer else "",
                approvers=approvers,
                today=clock.date(),
                rules=rules,
            )
            routing_status = decision.status
            approver_id = decision.approver_id
            workflow = WorkflowStatus.PENDING_SPECIALIST
            duplicate_of = None
            if decision.note:
                flags.append(SpecialistFlag(line=None, reason=decision.note))

        quote = Quote(
            draft_id=draft.draft_id,
            rfq_id=draft.rfq_id,
            customer_id=draft.customer_id,
            created_at=draft.created_at,
            prepared_by=draft.prepared_by,
            proposed_discount_pct=draft.proposed_discount_pct,
            status=routing_status,
            workflow_status=workflow,
            net_total=priced.net_total,
            list_total=priced.list_total,
            effective_discount_pct=priced.effective_discount_pct,
            approver_id=approver_id,
            duplicate_of=duplicate_of,
            line_signature=signature,
            specialist_review_flags=[flag.model_dump() for flag in flags],
        )
        session.add(quote)
        await session.flush()
        session.add_all(
            QuoteLine(
                quote_id=quote.id,
                line=item.line,
                part_number=item.part_number,
                description=item.description,
                quantity=item.quantity,
                unit=item.unit,
                extraction_confidence=item.extraction_confidence,
                list_price=item.list_price,
                unit_price=item.unit_price,
                price_source=item.price_source,
                extended_net=item.extended_net,
                extended_list=item.extended_list,
            )
            for item in priced.lines
        )
        await record_audit(
            session,
            actor_id="system",
            action="route",
            draft_id=draft.draft_id,
            status_before=None,
            status_after=workflow,
            detail={
                "status": routing_status,
                "approver_id": approver_id,
                "net_total": str(priced.net_total),
                "effective_discount_pct": str(priced.effective_discount_pct),
                "duplicate_of": duplicate_of,
            },
            when=clock,
        )
        results.append(
            RoutingResult(
                draft_id=draft.draft_id,
                status=routing_status,
                net_total=priced.net_total,
                effective_discount_pct=priced.effective_discount_pct,
                approver_id=approver_id,
                specialist_review_flags=flags,
                duplicate_of=duplicate_of,
            )
        )

    await session.commit()
    write_routing_results(results, output_path or Path(settings.OUTPUT_PATH))
    return results


def _can_view(user: Approver, quote: Quote) -> bool:
    if user.role == ApproverRole.QUOTE_SPECIALIST:
        return True
    return quote.approver_id == user.approver_id


async def list_quotes(session: AsyncSession, user: Approver) -> list[QuoteSummary]:
    stmt = select(Quote).order_by(Quote.created_at)
    if user.role == ApproverRole.QUOTE_SPECIALIST:
        stmt = stmt.where(Quote.workflow_status != WorkflowStatus.DUPLICATE)
    else:
        stmt = stmt.where(Quote.approver_id == user.approver_id)
    quotes = (await session.scalars(stmt)).all()
    return [_to_summary(quote) for quote in quotes]


async def get_quote(session: AsyncSession, draft_id: str, user: Approver) -> QuoteDetail:
    quote = await session.scalar(select(Quote).where(Quote.draft_id == draft_id))
    if quote is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quote not found")
    if not _can_view(user, quote):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not allowed to view this quote"
        )
    lines = (await session.scalars(select(QuoteLine).where(QuoteLine.quote_id == quote.id))).all()
    return _to_detail(quote, list(lines))


async def decide_quote(
    session: AsyncSession,
    draft_id: str,
    user: Approver,
    action: str,
    comment: str | None,
) -> QuoteDetail:
    quote = await session.scalar(select(Quote).where(Quote.draft_id == draft_id))
    if quote is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quote not found")
    if quote.workflow_status in {
        WorkflowStatus.APPROVED,
        WorkflowStatus.REJECTED,
        WorkflowStatus.DUPLICATE,
    }:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Quote is already {quote.workflow_status}",
        )

    before = quote.workflow_status
    if quote.workflow_status == WorkflowStatus.PENDING_SPECIALIST:
        if user.role != ApproverRole.QUOTE_SPECIALIST:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only a quote specialist can review this quote",
            )
        step = "specialist"
        if action == "reject":
            after = WorkflowStatus.REJECTED
        elif quote.status == RoutingStatus.SPECIALIST_ONLY:
            after = WorkflowStatus.APPROVED
        else:
            after = WorkflowStatus.PENDING_APPROVER
    elif quote.workflow_status == WorkflowStatus.PENDING_APPROVER:
        if user.approver_id != quote.approver_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the routed approver can decide this quote",
            )
        step = "approver"
        after = WorkflowStatus.APPROVED if action == "approve" else WorkflowStatus.REJECTED
    else:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Quote cannot be decided")

    quote.workflow_status = after
    session.add(
        ApprovalDecision(
            quote_id=quote.id,
            actor_id=user.approver_id,
            action=action,
            step=step,
            comment=comment,
            created_at=settings.reference_now(),
        )
    )
    await record_audit(
        session,
        actor_id=user.approver_id,
        action=action,
        draft_id=quote.draft_id,
        status_before=before,
        status_after=after,
        detail={"step": step, "comment": comment},
    )
    await session.commit()
    lines = (await session.scalars(select(QuoteLine).where(QuoteLine.quote_id == quote.id))).all()
    return _to_detail(quote, list(lines))
