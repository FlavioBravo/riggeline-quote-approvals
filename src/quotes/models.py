from datetime import datetime
from decimal import Decimal

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON

from src.database import Base, IsoDateTime, Money


class Quote(Base):
    __tablename__ = "quote"

    id: Mapped[int] = mapped_column(primary_key=True)
    draft_id: Mapped[str] = mapped_column(String(32), unique=True)
    rfq_id: Mapped[str] = mapped_column(String(32), index=True)
    customer_id: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(IsoDateTime)
    prepared_by: Mapped[str] = mapped_column(String(32))
    proposed_discount_pct: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(32))
    workflow_status: Mapped[str] = mapped_column(String(32))
    net_total: Mapped[Decimal] = mapped_column(Money)
    list_total: Mapped[Decimal] = mapped_column(Money)
    effective_discount_pct: Mapped[Decimal] = mapped_column(Money)
    approver_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    duplicate_of: Mapped[str | None] = mapped_column(String(32), nullable=True)
    line_signature: Mapped[str] = mapped_column(String(2000))
    specialist_review_flags: Mapped[list] = mapped_column(JSON)


class QuoteLine(Base):
    __tablename__ = "quote_line"

    id: Mapped[int] = mapped_column(primary_key=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quote.id"))
    line: Mapped[int]
    part_number: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(String(500))
    quantity: Mapped[int]
    unit: Mapped[str] = mapped_column(String(16))
    extraction_confidence: Mapped[float]
    list_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    unit_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    price_source: Mapped[str] = mapped_column(String(32))
    extended_net: Mapped[Decimal] = mapped_column(Money)
    extended_list: Mapped[Decimal] = mapped_column(Money)


class ApprovalDecision(Base):
    __tablename__ = "approval_decision"

    id: Mapped[int] = mapped_column(primary_key=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quote.id"))
    actor_id: Mapped[str] = mapped_column(String(32))
    action: Mapped[str] = mapped_column(String(32))
    step: Mapped[str] = mapped_column(String(32))
    comment: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(IsoDateTime)
