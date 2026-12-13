"""Login-context dependencies (S2-IAM stubs).

The ticket says: org_id comes from the login context; permission codes
crm.contract.read / crm.contract.write / crm.contract.delete apply to the
CRUD endpoints; when IAM (S2-IAM) is not ready, stub dependencies are
allowed.

This module is that stub. Every stub decision is marked in STUB DECISIONS in
the README ("Integration points") — swapping this module for the real IAM
dependency is the only integration change needed.

Stub behaviour:
- Identity is read from headers: X-Org-Id / X-Site-Id / X-User-Id (UUIDs).
  Missing headers fall back to fixed fictional defaults so local runs work
  without IAM; the real IAM dependency replaces this entirely.
- Permission codes: the stub grants all three codes. The check itself
  (`require_permission`) is real: it raises 403 CRM_FORBIDDEN when the
  identity lacks the code, so enforcing logic is testable pre-IAM.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from fastapi import Header

from .errors import CRMError

PERM_CONTRACT_READ = "crm.contract.read"
PERM_CONTRACT_WRITE = "crm.contract.write"
PERM_CONTRACT_DELETE = "crm.contract.delete"

ALL_KNOWN_PERMISSIONS = (PERM_CONTRACT_READ, PERM_CONTRACT_WRITE,
                         PERM_CONTRACT_DELETE)

# Fictional fixed identities (fabricated data only, per the ticket).
DEFAULT_ORG_ID = uuid.UUID("00000000-0000-4000-8000-000000000001")
DEFAULT_SITE_ID = uuid.UUID("00000000-0000-4000-8000-000000000002")
DEFAULT_USER_ID = uuid.UUID("00000000-0000-4000-8000-000000000003")


@dataclass
class Identity:
    org_id: uuid.UUID
    site_id: uuid.UUID
    user_id: uuid.UUID
    permissions: set[str] = field(default_factory=set)

    def has(self, permission: str) -> bool:
        return permission in self.permissions


def get_identity(
    x_org_id: uuid.UUID | None = Header(default=None),
    x_site_id: uuid.UUID | None = Header(default=None),
    x_user_id: uuid.UUID | None = Header(default=None),
) -> Identity:
    """Login context stub: org_id always derives from the login context,
    never from the request body."""
    return Identity(
        org_id=x_org_id or DEFAULT_ORG_ID,
        site_id=x_site_id or DEFAULT_SITE_ID,
        user_id=x_user_id or DEFAULT_USER_ID,
        permissions=set(ALL_KNOWN_PERMISSIONS),
    )


def require_permission(permission: str):
    from fastapi import Depends

    def _check(identity: Identity = Depends(get_identity)) -> Identity:
        if not identity.has(permission):
            raise CRMError(status_code=403, code="CRM_FORBIDDEN",
                           message="missing permission",
                           details={"required_permission": permission})
        return identity
    return _check
