"""Read-only stand-in for SAP.

The nightly reporting export is the only SAP data this service uses.
submit_quote() always refuses. Production would keep that refusal: a person
sends the quote after approval, outside this service.
"""

import csv
import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from src.reporting.models import Approver, ContractPrice, Customer, Product, ReportingExport


class SapWriteDisabled(Exception):
    """Raised when code tries to write a quote back to SAP."""


def submit_quote(_payload: dict[str, object]) -> None:
    """Refuse a SAP write. Reads go through load_snapshot(), never through SAP."""
    raise SapWriteDisabled(
        "Quotes are not written to SAP. A person sends the quote after approval."
    )


def _blank(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text or None


def _parse_date(value: str | None) -> date | None:
    text = _blank(value)
    if text is None:
        return None
    return date.fromisoformat(text)


def parse_approvers(path: Path) -> list[Approver]:
    approvers: list[Approver] = []
    with path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            approvers.append(
                Approver(
                    approver_id=row["approver_id"].strip(),
                    name=row["name"].strip(),
                    role=row["role"].strip(),
                    region=row["region"].strip(),
                    backup_approver_id=_blank(row.get("backup_approver_id")),
                    out_of_office_from=_parse_date(row.get("out_of_office_from")),
                    out_of_office_to=_parse_date(row.get("out_of_office_to")),
                )
            )
    return approvers


def _parse_products(path: Path) -> list[Product]:
    products: list[Product] = []
    with path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            products.append(
                Product(
                    part_number=row["part_number"].strip(),
                    description=row["description"].strip(),
                    category=row["category"].strip(),
                    unit=row["unit"].strip(),
                    list_price=Decimal(row["list_price"].strip()),
                    status=row["status"].strip(),
                    replaced_by=_blank(row.get("replaced_by")),
                    primary_warehouse=row["primary_warehouse"].strip(),
                )
            )
    return products


def _parse_customers(path: Path) -> list[Customer]:
    customers: list[Customer] = []
    with path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            customers.append(
                Customer(
                    customer_id=row["customer_id"].strip(),
                    name=row["name"].strip(),
                    region=row["region"].strip(),
                    pricing_tier=row["pricing_tier"].strip(),
                )
            )
    return customers


def _parse_contracts(path: Path) -> list[ContractPrice]:
    contracts: list[ContractPrice] = []
    with path.open(newline="") as handle:
        for row in csv.DictReader(handle):
            contracts.append(
                ContractPrice(
                    customer_id=row["customer_id"].strip(),
                    part_number=row["part_number"].strip(),
                    contract_price=Decimal(row["contract_price"].strip()),
                    valid_from=date.fromisoformat(row["valid_from"].strip()),
                    valid_to=date.fromisoformat(row["valid_to"].strip()),
                )
            )
    return contracts


async def load_snapshot(session: AsyncSession, reporting_dir: Path) -> ReportingExport:
    """Replace the local read model with the nightly export. Does not write to SAP."""
    metadata = json.loads((reporting_dir / "export_metadata.json").read_text())
    exported_at = datetime.fromisoformat(metadata["exported_at"])

    for model in (ContractPrice, Product, Customer, Approver, ReportingExport):
        await session.execute(delete(model))

    session.add_all(_parse_products(reporting_dir / "products.csv"))
    session.add_all(_parse_customers(reporting_dir / "customers.csv"))
    session.add_all(_parse_contracts(reporting_dir / "contract_prices.csv"))
    session.add_all(parse_approvers(reporting_dir / "approvers.csv"))
    export = ReportingExport(source=metadata["source"], exported_at=exported_at)
    session.add(export)
    await session.flush()
    return export
