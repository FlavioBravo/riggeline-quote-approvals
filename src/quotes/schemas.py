from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_serializer


def _as_number(value: Decimal | None) -> float | None:
    if value is None:
        return None
    return float(value)


class SpecialistFlag(BaseModel):
    line: int | None
    reason: str


class DraftLineIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    line: int
    part_number: str
    description: str
    quantity: int
    unit: str
    extraction_confidence: float


class DraftIn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    draft_id: str
    rfq_id: str
    customer_id: str
    created_at: datetime
    prepared_by: str
    proposed_discount_pct: Decimal
    lines: list[DraftLineIn]


class RoutingResult(BaseModel):
    draft_id: str
    status: str
    net_total: Decimal
    effective_discount_pct: Decimal
    approver_id: str | None
    specialist_review_flags: list[SpecialistFlag]
    duplicate_of: str | None

    @field_serializer("net_total", "effective_discount_pct", when_used="json")
    def _serialize_money(self, value: Decimal) -> float:
        return float(value)


class DecisionIn(BaseModel):
    comment: str | None = Field(default=None, max_length=1000)


class QuoteLineOut(BaseModel):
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

    @field_serializer("list_price", "unit_price", "extended_net", "extended_list", when_used="json")
    def _serialize_money(self, value: Decimal | None) -> float | None:
        return _as_number(value)


class QuoteSummary(BaseModel):
    draft_id: str
    rfq_id: str
    customer_id: str
    status: str
    workflow_status: str
    net_total: Decimal
    effective_discount_pct: Decimal
    approver_id: str | None
    duplicate_of: str | None
    created_at: datetime

    @field_serializer("net_total", "effective_discount_pct", when_used="json")
    def _serialize_money(self, value: Decimal) -> float:
        return float(value)


class QuoteDetail(QuoteSummary):
    list_total: Decimal
    prepared_by: str
    proposed_discount_pct: Decimal
    specialist_review_flags: list[SpecialistFlag]
    lines: list[QuoteLineOut]

    @field_serializer("list_total", "proposed_discount_pct", when_used="json")
    def _serialize_more_money(self, value: Decimal) -> float:
        return float(value)
