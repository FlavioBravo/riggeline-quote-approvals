from datetime import date
from decimal import Decimal
from pathlib import Path

from src.approvals.rules import load_rules, route_approval
from src.quotes.constants import RoutingStatus
from src.sap.client import parse_approvers

APPROVERS = parse_approvers(Path("data-pack_platform/reporting_db/approvers.csv"))
RULES = load_rules()
TODAY = date(2026, 10, 12)


def _route(discount: str, net: str, region: str):
    return route_approval(
        effective_discount=Decimal(discount),
        net_total=Decimal(net),
        region=region,
        approvers=APPROVERS,
        today=TODAY,
        rules=RULES,
    )


def test_specialist_only_tier() -> None:
    decision = _route("8.00", "920.00", "West")
    assert decision.status == RoutingStatus.SPECIALIST_ONLY
    assert decision.approver_id is None

    at_cap = _route("15.00", "24999.99", "East")
    assert at_cap.status == RoutingStatus.SPECIALIST_ONLY
    assert at_cap.approver_id is None


def test_regional_manager_tier() -> None:
    by_discount = _route("18.00", "1000.00", "West")
    assert by_discount.status == RoutingStatus.APPROVER_REQUIRED
    assert by_discount.approver_id == "U01"

    at_manager_cap = _route("25.00", "1000.00", "East")
    assert at_manager_cap.approver_id == "U03"

    by_total = _route("5.00", "25000.00", "East")
    assert by_total.status == RoutingStatus.APPROVER_REQUIRED
    assert by_total.approver_id == "U03"


def test_vp_tier() -> None:
    decision = _route("30.00", "500.00", "East")
    assert decision.status == RoutingStatus.APPROVER_REQUIRED
    assert decision.approver_id == "U05"

    large_and_deep = _route("30.00", "80000.00", "West")
    assert large_and_deep.approver_id == "U05"


def test_backup_approver_when_central_manager_is_out() -> None:
    decision = _route("22.00", "4000.00", "Central")
    assert decision.status == RoutingStatus.APPROVER_REQUIRED
    assert decision.approver_id == "U04"
    assert decision.note is None
