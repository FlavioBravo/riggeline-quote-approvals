from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from src.database import Base, IsoDateTime, Money


class Product(Base):
    __tablename__ = "product"

    part_number: Mapped[str] = mapped_column(String(32), primary_key=True)
    description: Mapped[str] = mapped_column(String(500))
    category: Mapped[str] = mapped_column(String(80))
    unit: Mapped[str] = mapped_column(String(16))
    list_price: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(32))
    replaced_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    primary_warehouse: Mapped[str] = mapped_column(String(16))


class Customer(Base):
    __tablename__ = "customer"

    customer_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    region: Mapped[str] = mapped_column(String(32))
    pricing_tier: Mapped[str] = mapped_column(String(32))


class ContractPrice(Base):
    __tablename__ = "contract_price"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[str] = mapped_column(String(32), index=True)
    part_number: Mapped[str] = mapped_column(String(32), index=True)
    contract_price: Mapped[Decimal] = mapped_column(Money)
    valid_from: Mapped[date]
    valid_to: Mapped[date]


class Approver(Base):
    __tablename__ = "approver"

    approver_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(64))
    region: Mapped[str] = mapped_column(String(32))
    backup_approver_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    out_of_office_from: Mapped[date | None]
    out_of_office_to: Mapped[date | None]


class ReportingExport(Base):
    __tablename__ = "reporting_export"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(200))
    exported_at: Mapped[datetime] = mapped_column(IsoDateTime)
