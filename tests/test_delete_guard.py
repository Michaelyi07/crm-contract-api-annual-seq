"""AC4: deleting a contract with esign_status=pending returns 409, plus the
other guard branches. Status/esign states that no POST path can produce are
seeded directly (the contract status-flow ticket owns those transitions)."""
from __future__ import annotations

import pytest

from tests.helpers import (BASE_HEADERS, current_row, freeze_clock,
                           make_client, seed_company, seed_contract_direct)


@pytest.fixture(autouse=True)
def _frozen_2026(monkeypatch):
    freeze_clock(monkeypatch, 2026)


def test_delete_pending_esign_409_and_row_untouched(pg_database):
    """AC4 (verbatim): esign_status=pending -> 409; deleted_at stays NULL."""
    org = BASE_HEADERS["X-Org-Id"]
    contract_id = seed_contract_direct(pg_database, org, status="draft",
                                       esign_status="pending")
    with make_client() as client:
        resp = client.delete(f"/api/crm/contracts/{contract_id}",
                             headers=BASE_HEADERS)
        assert resp.status_code == 409
        body = resp.json()
        assert body["code"] == "CRM_CONTRACT_DELETE_BLOCKED"
        assert body["details"] == {"status": "draft", "esign_status": "pending"}
        # the guard runs BEFORE the soft delete: re-read shows the row intact
        row = current_row(pg_database, contract_id)
        assert row["deleted_at"] is None
        assert row["status"] == "draft"
        assert row["esign_status"] == "pending"


def test_delete_draft_not_started_204(pg_database):
    org = BASE_HEADERS["X-Org-Id"]
    contract_id = seed_contract_direct(pg_database, org, status="draft",
                                       esign_status="not_started")
    with make_client() as client:
        resp = client.delete(f"/api/crm/contracts/{contract_id}",
                             headers=BASE_HEADERS)
        assert resp.status_code == 204
        row = current_row(pg_database, contract_id)
        assert row["deleted_at"] is not None


def test_delete_non_draft_status_409(pg_database):
    org = BASE_HEADERS["X-Org-Id"]
    contract_id = seed_contract_direct(pg_database, org, status="active",
                                       esign_status="not_started")
    with make_client() as client:
        resp = client.delete(f"/api/crm/contracts/{contract_id}",
                             headers=BASE_HEADERS)
        assert resp.status_code == 409
        assert resp.json()["code"] == "CRM_CONTRACT_DELETE_BLOCKED"
        row = current_row(pg_database, contract_id)
        assert row["deleted_at"] is None


def test_delete_signed_contract_409(pg_database):
    org = BASE_HEADERS["X-Org-Id"]
    contract_id = seed_contract_direct(pg_database, org, status="active",
                                       esign_status="signed")
    with make_client() as client:
        resp = client.delete(f"/api/crm/contracts/{contract_id}",
                             headers=BASE_HEADERS)
        assert resp.status_code == 409
        assert resp.json()["code"] == "CRM_CONTRACT_DELETE_BLOCKED"
