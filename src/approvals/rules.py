from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from src.config import settings
from src.quotes.constants import ApproverRole, RoutingStatus
from src.reporting.models import Approver


class StockRetry(BaseModel):
    attempts: int = Field(ge=1)
    timeout_seconds: float = Field(gt=0)
    backoff_seconds: float = Field(ge=0)


class ApprovalRules(BaseModel):
    confidence_threshold: Decimal
    stock_stale_hours: int = Field(ge=0)
    reporting_stale_hours: int = Field(ge=0)
    duplicate_window_hours: int = Field(ge=0)
    specialist_max_discount_pct: Decimal
    specialist_max_net_total: Decimal
    manager_max_discount_pct: Decimal
    stock_retry: StockRetry


@dataclass(frozen=True)
class RoutingDecision:
    status: RoutingStatus
    approver_id: str | None
    note: str | None = None


def load_rules(path: Path | None = None) -> ApprovalRules:
    """Read the YAML policy from disk. Called on every routing pass."""
    rules_path = path or Path(settings.APPROVAL_RULES_PATH)
    raw = yaml.safe_load(rules_path.read_text())
    return ApprovalRules.model_validate(raw)


def _is_out(approver: Approver, today: date) -> bool:
    if approver.out_of_office_from is None or approver.out_of_office_to is None:
        return False
    return approver.out_of_office_from <= today <= approver.out_of_office_to


def _apply_backup(
    approver: Approver, approvers: list[Approver], today: date
) -> tuple[Approver, str | None]:
    by_id = {item.approver_id: item for item in approvers}
    seen: set[str] = set()
    current = approver
    while _is_out(current, today):
        seen.add(current.approver_id)
        backup_id = current.backup_approver_id
        if not backup_id or backup_id in seen or backup_id not in by_id:
            return current, f"{current.approver_id} is out of office and has no backup"
        current = by_id[backup_id]
    return current, None


def _regional_manager(approvers: list[Approver], region: str) -> Approver | None:
    for approver in approvers:
        if approver.role == ApproverRole.REGIONAL_MANAGER and approver.region == region:
            return approver
    return None


def _vp(approvers: list[Approver]) -> Approver | None:
    for approver in approvers:
        if approver.role == ApproverRole.VP_SALES:
            return approver
    return None


def route_approval(
    *,
    effective_discount: Decimal,
    net_total: Decimal,
    region: str,
    approvers: list[Approver],
    today: date,
    rules: ApprovalRules,
) -> RoutingDecision:
    """Pick the tier from effective discount and net total, then apply an out-of-office backup.

    The VP wins when the discount is over the manager cap, even if the total is also large.
    """
    needs_vp = effective_discount > rules.manager_max_discount_pct
    needs_manager = (
        effective_discount > rules.specialist_max_discount_pct
        or net_total >= rules.specialist_max_net_total
    )
    if needs_vp:
        approver = _vp(approvers)
        missing = "no VP of Sales is configured"
    elif needs_manager:
        approver = _regional_manager(approvers, region)
        missing = f"no regional manager for region {region}"
    else:
        return RoutingDecision(status=RoutingStatus.SPECIALIST_ONLY, approver_id=None)

    if approver is None:
        return RoutingDecision(
            status=RoutingStatus.APPROVER_REQUIRED, approver_id=None, note=missing
        )
    chosen, note = _apply_backup(approver, approvers, today)
    return RoutingDecision(
        status=RoutingStatus.APPROVER_REQUIRED, approver_id=chosen.approver_id, note=note
    )
