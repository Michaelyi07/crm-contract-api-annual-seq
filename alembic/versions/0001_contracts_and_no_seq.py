"""initial schema: crm_companies (integration stub), crm_contracts,
crm_contract_no_seq (ticketed allocator table).

Revision ID: 0001
Revises: -
Create Date: 2026-12-13
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def _uuid() -> pg.UUID:
    return pg.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "crm_companies",
        sa.Column("id", _uuid(), primary_key=True),
        sa.Column("org_id", _uuid(), nullable=False, index=True),
        sa.Column("site_id", _uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("uscc", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", _uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.create_table(
        "crm_contracts",
        sa.Column("id", _uuid(), primary_key=True),
        sa.Column("org_id", _uuid(), nullable=False, index=True),
        sa.Column("site_id", _uuid(), nullable=False),
        sa.Column("company_id", _uuid(), nullable=False, index=True),
        sa.Column("opportunity_id", _uuid(), nullable=True),
        sa.Column("contract_no", sa.String(length=64), nullable=False),
        sa.Column("party_a_name", sa.Text(), nullable=False),
        sa.Column("party_a_uscc", sa.Text(), nullable=False),
        sa.Column("party_b_name", sa.Text(), nullable=False),
        sa.Column("party_b_uscc", sa.Text(), nullable=False),
        sa.Column("amount_fen", sa.BigInteger(), nullable=False),
        sa.Column("sign_date", sa.Date(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("esign_status", sa.String(length=32), nullable=False),
        sa.Column("esign_flow_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", _uuid(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("amount_fen >= 0", name="ck_contracts_amount_nonneg"),
    )
    # Uniqueness of contract_no per org among live rows; soft-deleted rows may
    # release the number for reuse.
    op.create_index(
        "uq_crm_contracts_org_contract_no",
        "crm_contracts",
        ["org_id", "contract_no"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    # note: company_id index comes from Column(index=True) inside
    # create_table (ix_crm_contracts_company_id) — a second explicit
    # op.create_index with the same name would collide (E282).

    op.create_table(
        "crm_contract_no_seq",
        sa.Column("org_id", _uuid(), primary_key=True),
        sa.Column("year", sa.Integer(), primary_key=True),
        sa.Column("last_no", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("last_no >= 0", name="ck_contract_no_seq_nonneg"),
    )


def downgrade() -> None:
    op.drop_table("crm_contract_no_seq")
    op.drop_index("uq_crm_contracts_org_contract_no", table_name="crm_contracts")
    op.drop_table("crm_contracts")
    op.drop_table("crm_companies")
