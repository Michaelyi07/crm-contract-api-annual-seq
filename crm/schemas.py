"""Pydantic schemas for the contract endpoints.

PATCH rules (per ticket):
- `updated_at` is REQUIRED and acts as the optimistic-lock token (mismatch
  -> 409 CRM_CONFLICT).
- `status` / `esign_status` / `esign_flow_id` are immutable via PATCH
  (owned by the contract status-flow ticket); carrying any of them returns
  422 CRM_IMMUTABLE_FIELD before any session work.
- `contract_no` is create-only: it is not a PATCH field.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field

IMMUTABLE_PATCH_FIELDS = ("status", "esign_status", "esign_flow_id")


class ContractCreate(BaseModel):
    company_id: uuid.UUID
    opportunity_id: uuid.UUID | None = None
    party_a_name: str = Field(min_length=1, max_length=200)
    party_a_uscc: str = Field(min_length=1, max_length=64)
    party_b_name: str | None = Field(default=None, max_length=200)
    party_b_uscc: str | None = Field(default=None, max_length=64)
    amount_fen: int = Field(ge=0)
    sign_date: date
    start_date: date
    end_date: date
    contract_no: str | None = Field(default=None, max_length=64)


class ContractPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    updated_at: datetime
    opportunity_id: uuid.UUID | None = None
    party_a_name: str | None = Field(default=None, min_length=1, max_length=200)
    party_a_uscc: str | None = Field(default=None, min_length=1, max_length=64)
    party_b_name: str | None = Field(default=None, min_length=1, max_length=200)
    party_b_uscc: str | None = Field(default=None, min_length=1, max_length=64)
    amount_fen: int | None = Field(default=None, ge=0)
    sign_date: date | None = None
    start_date: date | None = None
    end_date: date | None = None
    # status / esign_status / esign_flow_id are intentionally NOT declared:
    # model_config extra="forbid" rejects them, and crm.errors maps those
    # extra_forbidden errors to 422 CRM_IMMUTABLE_FIELD.


class ContractOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    company_id: uuid.UUID
    opportunity_id: uuid.UUID | None
    contract_no: str
    party_a_name: str
    party_a_uscc: str
    party_b_name: str
    party_b_uscc: str
    amount_fen: int
    sign_date: date
    start_date: date
    end_date: date
    status: str
    esign_status: str
    esign_flow_id: str | None
    org_id: uuid.UUID
    site_id: uuid.UUID
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None
