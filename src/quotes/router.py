from fastapi import APIRouter, HTTPException, status

from src.quotes.dependencies import SessionDep, StockDep, UserDep
from src.quotes.schemas import DecisionIn, QuoteDetail, QuoteSummary, RoutingResult
from src.quotes.service import decide_quote, get_quote, list_quotes, load_drafts, process_drafts

router = APIRouter(prefix="/quotes", tags=["quotes"])

_EDIT_DETAIL = (
    "Quote editing is not implemented. An edit would reprice the lines from the "
    "reporting snapshot, recheck stock, reroute from the current approval rules, "
    "and write an audit row with the before and after values."
)


@router.post(
    "/process-samples",
    response_model=list[RoutingResult],
    summary="Price and route the sample drafts",
    description="Reads the sample drafts, persists each quote, and writes routing_results.json.",
)
async def process_samples(session: SessionDep, fetch_stock: StockDep) -> list[RoutingResult]:
    return await process_drafts(session, load_drafts(), fetch_stock=fetch_stock)


@router.get("", response_model=list[QuoteSummary], summary="List quotes visible to the caller")
async def list_quote_queue(session: SessionDep, user: UserDep) -> list[QuoteSummary]:
    return await list_quotes(session, user)


@router.get("/{draft_id}", response_model=QuoteDetail, summary="Get one quote")
async def read_quote(draft_id: str, session: SessionDep, user: UserDep) -> QuoteDetail:
    return await get_quote(session, draft_id, user)


@router.post("/{draft_id}/approve", response_model=QuoteDetail, summary="Approve the current step")
async def approve_quote(
    draft_id: str,
    session: SessionDep,
    user: UserDep,
    body: DecisionIn | None = None,
) -> QuoteDetail:
    comment = body.comment if body else None
    return await decide_quote(session, draft_id, user, "approve", comment)


@router.post("/{draft_id}/reject", response_model=QuoteDetail, summary="Reject the quote")
async def reject_quote(
    draft_id: str,
    session: SessionDep,
    user: UserDep,
    body: DecisionIn | None = None,
) -> QuoteDetail:
    comment = body.comment if body else None
    return await decide_quote(session, draft_id, user, "reject", comment)


@router.patch("/{draft_id}", summary="Edit a quote", status_code=status.HTTP_501_NOT_IMPLEMENTED)
async def edit_quote(draft_id: str, user: UserDep) -> None:
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail=f"{_EDIT_DETAIL} Quote {draft_id} was not changed.",
    )
