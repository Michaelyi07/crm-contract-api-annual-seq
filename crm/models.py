"""SQLAlchemy 2 models. Unified conventions from the ticket, applied to every
business table: id (UUID), org_id, site_id, created_at, created_by,
updated_at, deleted_at (soft delete); monetary amounts stored as integer
cents (`amount_fen`).

`CrmCompany` is the integration stub for the S2-CRM companies ticket: this
ticket only needs a company id to snapshot party-b fields from, so a minimal
fictional companies table is provided locally. The real companies table from
the sibling ticket replaces it (see README "Integration points").
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Timestamped:
    """Unified ticket columns shared by all business tables."""
    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True),
                                              index=True, nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True),
                                               nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True),
                                                  nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True)


class CrmCompany(Base, Timestamped):
    """Integration stub for the companies ticket (fictional data only)."""
    __tablename__ = "crm_companies"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True),
                                          primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    uscc: Mapped[str] = mapped_column(Text, nullable=False)


class CrmContract(Base, Timestamped):
    __tablename__ = "crm_contracts"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True),
                                          primary_key=True, default=uuid.uuid4)
    company_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True),
                                                  nullable=False, index=True)
    opportunity_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), nullable=True)
    contract_no: Mapped[str] = mapped_column(String(64), nullable=False)
    party_a_name: Mapped[str] = mapped_column(Text, nullable=False)
    party_a_uscc: Mapped[str] = mapped_column(Text, nullable=False)
    party_b_name: Mapped[str] = mapped_column(Text, nullable=False)
    party_b_uscc: Mapped[str] = mapped_column(Text, nullable=False)
    amount_fen: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sign_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    # Immutable after create: owned by the contract status-flow ticket.
    status: Mapped[str] = mapped_column(String(32), nullable=False,
                                        default="draft")
    esign_status: Mapped[str] = mapped_column(String(32), nullable=False,
                                              default="not_started")
    esign_flow_id: Mapped[str | None] = mapped_column(String(64),
                                                      nullable=True)


class CrmContractNoSeq(Base):
    """Ticketed allocator table: crm_contract_no_seq(org_id, year, last_no).

    One row per (org_id, year); the allocator serialises on a
    SELECT ... FOR UPDATE row lock, so concurrent creates on the same
    org/year are strictly serialised while different orgs/years never block
    each other.
    """
    __tablename__ = "crm_contract_no_seq"

    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True),
                                              primary_key=True)
    year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_no: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)
