from datetime import datetime
from decimal import Decimal

from src.config import settings
from src.quotes.constants import RoutingStatus
from src.quotes.schemas import DraftIn, DraftLineIn
from src.quotes.service import load_drafts, process_drafts
from tests.conftest import fresh_stock

CREATED = datetime.fromisoformat("2026-10-12T08:00:00-05:00")
LATER = datetime.fromisoformat("2026-10-12T09:00:00-05:00")


def _line(part: str, quantity: int = 2) -> DraftLineIn:
    return DraftLineIn(
        line=1,
        part_number=part,
        description="part",
        quantity=quantity,
        unit="EA",
        extraction_confidence=0.97,
    )


def _draft(draft_id: str, rfq_id: str, created_at: datetime, quantity: int = 2) -> DraftIn:
    return DraftIn(
        draft_id=draft_id,
        rfq_id=rfq_id,
        customer_id="C1002",
        created_at=created_at,
        prepared_by="S01",
        proposed_discount_pct=Decimal("8"),
        lines=[_line("RL104165", quantity)],
    )


async def test_duplicate_of_an_earlier_draft_creates_no_second_approval(session, tmp_path) -> None:
    original = _draft("DQ-1", "RFQ-9", CREATED)
    duplicate = _draft("DQ-2", "RFQ-9", LATER)
    other = _draft("DQ-3", "RFQ-9", LATER, quantity=9)

    results = await process_drafts(
        session,
        [original, duplicate, other],
        fetch_stock=fresh_stock,
        output_path=tmp_path / "routing_results.json",
    )

    by_id = {item.draft_id: item for item in results}
    assert by_id["DQ-1"].status == RoutingStatus.SPECIALIST_ONLY
    assert by_id["DQ-1"].duplicate_of is None
    assert by_id["DQ-2"].status == RoutingStatus.DUPLICATE
    assert by_id["DQ-2"].duplicate_of == "DQ-1"
    assert by_id["DQ-2"].approver_id is None
    assert by_id["DQ-3"].status != RoutingStatus.DUPLICATE
    assert by_id["DQ-3"].duplicate_of is None


async def test_sample_file_marks_dq_24110_as_duplicate_of_dq_24102(session, tmp_path) -> None:
    results = await process_drafts(
        session,
        load_drafts(),
        fetch_stock=fresh_stock,
        now=settings.reference_now(),
        output_path=tmp_path / "routing_results.json",
    )
    by_id = {item.draft_id: item for item in results}
    assert [item.draft_id for item in results] == [
        "DQ-24101",
        "DQ-24102",
        "DQ-24103",
        "DQ-24104",
        "DQ-24105",
        "DQ-24106",
        "DQ-24107",
        "DQ-24108",
        "DQ-24109",
        "DQ-24110",
    ]
    assert by_id["DQ-24110"].status == RoutingStatus.DUPLICATE
    assert by_id["DQ-24110"].duplicate_of == "DQ-24102"
    assert by_id["DQ-24110"].approver_id is None

    expired = by_id["DQ-24107"].specialist_review_flags
    assert any(flag.line == 1 and "expired" in flag.reason for flag in expired)
    low_confidence = by_id["DQ-24105"].specialist_review_flags
    assert any(flag.line == 3 and "0.62" in flag.reason for flag in low_confidence)
    assert by_id["DQ-24101"].status == RoutingStatus.SPECIALIST_ONLY
    assert by_id["DQ-24104"].approver_id == "U05"
    # Proposed 22% becomes 26.22% once contract prices are compared with list.
    assert by_id["DQ-24103"].effective_discount_pct == Decimal("26.22")
    assert by_id["DQ-24103"].approver_id == "U05"
    # Net total is at least $25,000 and the Central manager is out, so the backup approves.
    assert by_id["DQ-24106"].net_total == Decimal("47652.00")
    assert by_id["DQ-24106"].approver_id == "U04"
    assert by_id["DQ-24109"].approver_id == "U04"
