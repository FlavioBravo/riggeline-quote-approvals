from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.models import AuditEvent
from src.config import settings


async def record_audit(
    session: AsyncSession,
    *,
    actor_id: str,
    action: str,
    draft_id: str,
    status_before: str | None,
    status_after: str | None,
    detail: dict | None = None,
    when: datetime | None = None,
) -> AuditEvent:
    event = AuditEvent(
        actor_id=actor_id,
        action=action,
        draft_id=draft_id,
        status_before=status_before,
        status_after=status_after,
        detail=detail,
        created_at=when or settings.reference_now(),
    )
    session.add(event)
    await session.flush()
    return event
