"""create quote approval tables

Revision ID: 20261205_0001
Revises:
Create Date: 2026-12-05

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "20261205_0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "product",
        sa.Column("part_number", sa.String(length=32), primary_key=True),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("category", sa.String(length=80), nullable=False),
        sa.Column("unit", sa.String(length=16), nullable=False),
        sa.Column("list_price", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("replaced_by", sa.String(length=32), nullable=True),
        sa.Column("primary_warehouse", sa.String(length=16), nullable=False),
    )
    op.create_table(
        "customer",
        sa.Column("customer_id", sa.String(length=32), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("region", sa.String(length=32), nullable=False),
        sa.Column("pricing_tier", sa.String(length=32), nullable=False),
    )
    op.create_table(
        "contract_price",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("customer_id", sa.String(length=32), nullable=False),
        sa.Column("part_number", sa.String(length=32), nullable=False),
        sa.Column("contract_price", sa.String(length=32), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=False),
    )
    op.create_index("contract_price_customer_id_idx", "contract_price", ["customer_id"])
    op.create_index("contract_price_part_number_idx", "contract_price", ["part_number"])
    op.create_table(
        "approver",
        sa.Column("approver_id", sa.String(length=32), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("role", sa.String(length=64), nullable=False),
        sa.Column("region", sa.String(length=32), nullable=False),
        sa.Column("backup_approver_id", sa.String(length=32), nullable=True),
        sa.Column("out_of_office_from", sa.Date(), nullable=True),
        sa.Column("out_of_office_to", sa.Date(), nullable=True),
    )
    op.create_table(
        "reporting_export",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source", sa.String(length=200), nullable=False),
        sa.Column("exported_at", sa.String(length=40), nullable=False),
    )
    op.create_table(
        "quote",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("draft_id", sa.String(length=32), nullable=False),
        sa.Column("rfq_id", sa.String(length=32), nullable=False),
        sa.Column("customer_id", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.String(length=40), nullable=False),
        sa.Column("prepared_by", sa.String(length=32), nullable=False),
        sa.Column("proposed_discount_pct", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("workflow_status", sa.String(length=32), nullable=False),
        sa.Column("net_total", sa.String(length=32), nullable=False),
        sa.Column("list_total", sa.String(length=32), nullable=False),
        sa.Column("effective_discount_pct", sa.String(length=32), nullable=False),
        sa.Column("approver_id", sa.String(length=32), nullable=True),
        sa.Column("duplicate_of", sa.String(length=32), nullable=True),
        sa.Column("line_signature", sa.String(length=2000), nullable=False),
        sa.Column("specialist_review_flags", sa.JSON(), nullable=False),
        sa.UniqueConstraint("draft_id", name="quote_draft_id_key"),
    )
    op.create_index("quote_rfq_id_idx", "quote", ["rfq_id"])
    op.create_table(
        "quote_line",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("quote_id", sa.Integer(), sa.ForeignKey("quote.id"), nullable=False),
        sa.Column("line", sa.Integer(), nullable=False),
        sa.Column("part_number", sa.String(length=32), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit", sa.String(length=16), nullable=False),
        sa.Column("extraction_confidence", sa.Float(), nullable=False),
        sa.Column("list_price", sa.String(length=32), nullable=True),
        sa.Column("unit_price", sa.String(length=32), nullable=True),
        sa.Column("price_source", sa.String(length=32), nullable=False),
        sa.Column("extended_net", sa.String(length=32), nullable=False),
        sa.Column("extended_list", sa.String(length=32), nullable=False),
    )
    op.create_table(
        "approval_decision",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("quote_id", sa.Integer(), sa.ForeignKey("quote.id"), nullable=False),
        sa.Column("actor_id", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("step", sa.String(length=32), nullable=False),
        sa.Column("comment", sa.String(length=1000), nullable=True),
        sa.Column("created_at", sa.String(length=40), nullable=False),
    )
    op.create_table(
        "audit_event",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor_id", sa.String(length=32), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("draft_id", sa.String(length=32), nullable=False),
        sa.Column("status_before", sa.String(length=32), nullable=True),
        sa.Column("status_after", sa.String(length=32), nullable=True),
        sa.Column("detail", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.String(length=40), nullable=False),
    )
    op.create_index("audit_event_draft_id_idx", "audit_event", ["draft_id"])


def downgrade() -> None:
    op.drop_index("audit_event_draft_id_idx", table_name="audit_event")
    op.drop_table("audit_event")
    op.drop_table("approval_decision")
    op.drop_table("quote_line")
    op.drop_index("quote_rfq_id_idx", table_name="quote")
    op.drop_table("quote")
    op.drop_table("reporting_export")
    op.drop_table("approver")
    op.drop_index("contract_price_part_number_idx", table_name="contract_price")
    op.drop_index("contract_price_customer_id_idx", table_name="contract_price")
    op.drop_table("contract_price")
    op.drop_table("customer")
    op.drop_table("product")
