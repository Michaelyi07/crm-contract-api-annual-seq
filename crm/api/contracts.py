"""Ticketed routes: POST / GET / PATCH / DELETE /api/crm/contracts.

Permission codes (S2-IAM stub): crm.contract.read / crm.contract.write /
crm.contract.delete. org_id always comes from the login context (deps), so
cross-org access is a 404 indistinguishable from unknown/deleted.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from ..db import get_session
from ..deps import (PERM_CONTRACT_DELETE, PERM_CONTRACT_READ,
                    PERM_CONTRACT_WRITE, Identity, get_identity,
                    require_permission)
from ..schemas import ContractCreate, ContractOut, ContractPatch
from ..services import contract_service
from ..services.contract_service import (
    CODE_CONFLICT, CODE_CONTRACT_NOT_FOUND, CODE_DELETE_BLOCKED,
    CODE_NO_TAKEN, get_live_contract)

router = APIRouter(prefix="/api/crm/contracts", tags=["crm-contracts"])


@router.post("", status_code=201, response_model=ContractOut,
             responses={409: {"description": "manual contract_no taken"}})
def create_contract(
    payload: ContractCreate,
    session: Session = Depends(get_session),
    identity: Identity = Depends(require_permission(PERM_CONTRACT_WRITE)),
) -> ContractOut:
    contract = contract_service.create_contract(session, identity, payload)
    return ContractOut.model_validate(contract)


@router.get("/{contract_id}", response_model=ContractOut,
            responses={404: {"description": "unknown / deleted / cross-org"}})
def get_contract(
    contract_id: uuid.UUID,
    session: Session = Depends(get_session),
    identity: Identity = Depends(require_permission(PERM_CONTRACT_READ)),
) -> ContractOut:
    contract = get_live_contract(session, identity.org_id, contract_id)
    return ContractOut.model_validate(contract)


@router.patch("/{contract_id}", response_model=ContractOut,
              responses={
                  409: {"description": CODE_CONFLICT},
                  422: {"description": "immutable fields present"},
                  404: {"description": CODE_CONTRACT_NOT_FOUND},
              })
def patch_contract(
    contract_id: uuid.UUID,
    payload: ContractPatch,
    session: Session = Depends(get_session),
    identity: Identity = Depends(require_permission(PERM_CONTRACT_WRITE)),
) -> ContractOut:
    contract = contract_service.patch_contract(session, identity,
                                               contract_id, payload)
    return ContractOut.model_validate(contract)


@router.delete("/{contract_id}", status_code=204,
               responses={409: {"description": CODE_DELETE_BLOCKED},
                          404: {"description": CODE_CONTRACT_NOT_FOUND}})
def delete_contract(
    contract_id: uuid.UUID,
    session: Session = Depends(get_session),
    identity: Identity = Depends(require_permission(PERM_CONTRACT_DELETE)),
) -> Response:
    contract_service.delete_contract(session, identity, contract_id)
    return Response(status_code=204)
