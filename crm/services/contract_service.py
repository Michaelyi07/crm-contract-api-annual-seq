"""Contract service: CRUD business logic + the ticketed contract-number
allocator.

Allocator contract (from the ticket, verbatim semantics):
- Auto numbers look like {prefix}-{year}-{6-digit sequence}; the prefix comes
  from the CRM_CONTRACT_NO_PREFIX environment variable (default "HT"); the
  year comes from the clock, never from the request body.
- Sequence counters live in crm_contract_no_seq(org_id, year, last_no); the
  row for (org_id, year) is locked with SELECT ... FOR UPDATE inside the same
  transaction that inserts the contract, so concurrent creates serialise on
  the row lock: no duplicate numbers, no gaps. A rolled-back transaction
  never consumes a number. Different orgs/years use different rows and never
  block each other.
- Manually supplied contract_no only gets a uniqueness check within the org;
  a duplicate returns 409 CRM_CONTRACT_NO_TAKEN.
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..errors import CRMError
from ..models import CrmCompany, CrmContract, CrmContractNoSeq
from ..schemas import ContractCreate, ContractPatch

# Error codes surfaced by this service (tests and README reference these).
CODE_CONTRACT_NOT_FOUND = "CRM_CONTRACT_NOT_FOUND"
CODE_COMPANY_NOT_FOUND = "CRM_COMPANY_NOT_FOUND"
CODE_NO_TAKEN = "CRM_CONTRACT_NO_TAKEN"
CODE_CONFLICT = "CRM_CONFLICT"
CODE_DELETE_BLOCKED = "CRM_CONTRACT_DELETE_BLOCKED"
CODE_IMMUTABLE_FIELD = "CRM_IMMUTABLE_FIELD"

IMMUTABLE_PATCH_FIELDS = ("status", "esign_status", "esign_flow_id")


def utc_now() -> datetime:
    """Clock seam: the frozen-time rollover test monkeypatches this; the
    year in generated numbers comes from here, never from the payload."""
    return datetime.now(timezone.utc)


def contract_prefix() -> str:
    return os.environ.get("CRM_CONTRACT_NO_PREFIX", "HT")


def get_live_contract(session: Session, org_id: uuid.UUID,
                      contract_id: uuid.UUID) -> CrmContract:
    """org-scoped, not-deleted read; anything else is 404 (cross-org,
    deleted, or unknown ids are indistinguishable by design)."""
    stmt = select(CrmContract).where(
        CrmContract.id == contract_id,
        CrmContract.org_id == org_id,
        CrmContract.deleted_at.is_(None),
    )
    contract = session.execute(stmt).scalar_one_or_none()
    if contract is None:
        raise CRMError(status_code=404, code=CODE_CONTRACT_NOT_FOUND,
                       message="contract not found")
    return contract


def _allocate_contract_no(session: Session, org_id: uuid.UUID,
                          year: int) -> str:
    """Row-lock allocator. Must run inside the caller's transaction; the
    lock is released by the request-scoped commit/rollback.

    Insert-then-lock: the INSERT ... ON CONFLICT DO NOTHING makes the first
    allocation race-safe (the losing transaction simply inserts nothing and
    then takes the row lock on the winner's row), so no exception path is
    needed and no number can be consumed by a rolled-back transaction (the
    counter update lives in the same transaction as the contract insert).
    """
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    session.execute(
        pg_insert(CrmContractNoSeq)
        .values(org_id=org_id, year=year, last_no=0)
        .on_conflict_do_nothing(index_elements=["org_id", "year"])
    )
    seq = session.execute(
        select(CrmContractNoSeq).where(
            CrmContractNoSeq.org_id == org_id,
            CrmContractNoSeq.year == year,
        ).with_for_update()
    ).scalar_one()
    seq.last_no = seq.last_no + 1
    return f"{contract_prefix()}-{year}-{seq.last_no:06d}"


def _snapshot_party_b(session: Session, org_id: uuid.UUID,
                      payload: ContractCreate) -> tuple[str, str]:
    """Ticket rule: when the caller omits party-b name or USCC, the current
    company values are snapshotted at create time."""
    company = session.execute(
        select(CrmCompany).where(
            CrmCompany.id == payload.company_id,
            CrmCompany.org_id == org_id,
            CrmCompany.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if company is None:
        raise CRMError(status_code=404, code=CODE_COMPANY_NOT_FOUND,
                       message="company not found in this org")
    name = payload.party_b_name or company.name
    uscc = payload.party_b_uscc or company.uscc
    return name, uscc


def create_contract(session: Session, identity, payload: ContractCreate) -> CrmContract:
    now = utc_now()
    party_b_name, party_b_uscc = _snapshot_party_b(
        session, identity.org_id, payload)

    if payload.contract_no:
        duplicate = session.execute(
            select(CrmContract.id).where(
                CrmContract.org_id == identity.org_id,
                CrmContract.contract_no == payload.contract_no,
                CrmContract.deleted_at.is_(None),
            )
        ).scalar_one_or_none()
        if duplicate is not None:
            raise CRMError(
                status_code=409, code=CODE_NO_TAKEN,
                message="contract_no already taken in this org",
                details={"contract_no": payload.contract_no})
        contract_no = payload.contract_no
    else:
        contract_no = _allocate_contract_no(
            session, identity.org_id, now.year)

    contract = CrmContract(
        org_id=identity.org_id,
        site_id=identity.site_id,
        created_by=identity.user_id,
        company_id=payload.company_id,
        opportunity_id=payload.opportunity_id,
        contract_no=contract_no,
        party_a_name=payload.party_a_name,
        party_a_uscc=payload.party_a_uscc,
        party_b_name=party_b_name,
        party_b_uscc=party_b_uscc,
        amount_fen=payload.amount_fen,
        sign_date=payload.sign_date,
        start_date=payload.start_date,
        end_date=payload.end_date,
        status="draft",
        esign_status="not_started",
        created_at=now,
        updated_at=now,
    )
    session.add(contract)
    session.flush()
    return contract


def patch_contract(session: Session, identity, contract_id: uuid.UUID,
                   payload: ContractPatch) -> CrmContract:
    contract = get_live_contract(session, identity.org_id, contract_id)

    # Optimistic lock: the client must send the updated_at it last saw.
    if payload.updated_at != contract.updated_at:
        raise CRMError(
            status_code=409, code=CODE_CONFLICT,
            message="stale write: updated_at does not match current row",
            details={"current_updated_at": contract.updated_at.isoformat()})

    updates = payload.model_dump(exclude={"updated_at"}, exclude_none=True)
    for field, value in updates.items():
        setattr(contract, field, value)
    contract.updated_at = utc_now()
    session.flush()
    return contract


def delete_contract(session: Session, identity,
                    contract_id: uuid.UUID) -> None:
    contract = get_live_contract(session, identity.org_id, contract_id)
    # Ticket rule verbatim: soft delete only when status=draft AND
    # esign_status=not_started; the guard runs before deleted_at is set.
    if contract.status != "draft" or contract.esign_status != "not_started":
        raise CRMError(
            status_code=409, code=CODE_DELETE_BLOCKED,
            message="contract can only be deleted while status=draft and "
                    "esign_status=not_started",
            details={"status": contract.status,
                     "esign_status": contract.esign_status})
    contract.deleted_at = utc_now()
    session.flush()
