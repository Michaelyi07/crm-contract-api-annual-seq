"""AC1: success and failure cases for every endpoint (create/read/patch/
delete), all against a real PostgreSQL 16 disposable database."""
from __future__ import annotations

import uuid

import pytest

from tests.helpers import (BASE_HEADERS, OTHER_ORG_HEADERS, contract_payload,
                           current_row, freeze_clock, make_client,
                           seed_company)


@pytest.fixture(autouse=True)
def _real_clock(monkeypatch):
    """CRUD tests run on the real clock so created_at/updated_at ordering is
    meaningful; the frozen clock is only exercised by the allocator/rollover
    and delete-guard suites."""


def test_create_auto_number_success(pg_database):
    company_id = seed_company(pg_database)
    with make_client() as client:
        resp = client.post("/api/crm/contracts", json=contract_payload(company_id),
                           headers=BASE_HEADERS)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["contract_no"] == "HT-2026-000001"
    assert body["status"] == "draft"
    assert body["esign_status"] == "not_started"
    assert body["deleted_at"] is None
    assert body["created_by"] == BASE_HEADERS["X-User-Id"]


def test_create_party_b_snapshot_from_company(pg_database):
    company_id = seed_company(pg_database)
    with make_client() as client:
        # neither party-b field sent -> both snapshotted from company
        resp = client.post("/api/crm/contracts", json=contract_payload(company_id),
                           headers=BASE_HEADERS)
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["party_b_name"] == "星桥会展服务有限公司"
        assert body["party_b_uscc"] == "91330100MA2FAKE00X1"

        # one field sent -> the sent one wins, the other is snapshotted
        resp2 = client.post("/api/crm/contracts", json=contract_payload(
            company_id, party_b_name="乙方自定义名（虚构）"), headers=BASE_HEADERS)
        assert resp2.status_code == 201, resp2.text
        body2 = resp2.json()
        assert body2["party_b_name"] == "乙方自定义名（虚构）"
        assert body2["party_b_uscc"] == "91330100MA2FAKE00X1"


def test_create_unknown_company_404(pg_database):
    missing_company = str(uuid.uuid4())
    with make_client() as client:
        resp = client.post("/api/crm/contracts",
                           json=contract_payload(missing_company),
                           headers=BASE_HEADERS)
    assert resp.status_code == 404
    assert resp.json()["code"] == "CRM_COMPANY_NOT_FOUND"


def test_create_manual_no_taken_409(pg_database):
    company_id = seed_company(pg_database)
    with make_client() as client:
        first = client.post("/api/crm/contracts", json=contract_payload(
            company_id, contract_no="HT-MANUAL-0001"), headers=BASE_HEADERS)
        assert first.status_code == 201
        duplicate = client.post("/api/crm/contracts", json=contract_payload(
            company_id, contract_no="HT-MANUAL-0001"), headers=BASE_HEADERS)
    assert duplicate.status_code == 409
    assert duplicate.json()["code"] == "CRM_CONTRACT_NO_TAKEN"


def test_create_manual_unique_ok(pg_database):
    company_id = seed_company(pg_database)
    with make_client() as client:
        resp = client.post("/api/crm/contracts", json=contract_payload(
            company_id, contract_no="HT-MANUAL-0002"), headers=BASE_HEADERS)
    assert resp.status_code == 201
    assert resp.json()["contract_no"] == "HT-MANUAL-0002"


def test_get_success_and_cross_org_404(pg_database):
    company_id = seed_company(pg_database)
    with make_client() as client:
        created = client.post("/api/crm/contracts",
                              json=contract_payload(company_id),
                              headers=BASE_HEADERS).json()
        ok = client.get(f"/api/crm/contracts/{created['id']}",
                        headers=BASE_HEADERS)
        other = client.get(f"/api/crm/contracts/{created['id']}",
                           headers=OTHER_ORG_HEADERS)
        missing = client.get(f"/api/crm/contracts/{uuid.uuid4()}",
                             headers=BASE_HEADERS)
    assert ok.status_code == 200
    assert ok.json()["id"] == created["id"]
    assert other.status_code == 404
    assert other.json()["code"] == "CRM_CONTRACT_NOT_FOUND"
    assert missing.status_code == 404


def test_patch_success_and_stale_409(pg_database):
    from datetime import datetime

    def ts(value: str) -> datetime:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))

    company_id = seed_company(pg_database)
    with make_client() as client:
        created = client.post("/api/crm/contracts",
                              json=contract_payload(company_id),
                              headers=BASE_HEADERS).json()
        stale = dict(created)
        resp = client.patch(f"/api/crm/contracts/{created['id']}", json={
            "updated_at": created["updated_at"],
            "amount_fen": 2560000,
        }, headers=BASE_HEADERS)
        assert resp.status_code == 200, resp.text
        patched = resp.json()
        assert patched["amount_fen"] == 2560000
        assert ts(patched["updated_at"]) > ts(created["updated_at"])

        # replay the old write: stale updated_at -> 409 + server timestamp
        replay = client.patch(f"/api/crm/contracts/{created['id']}", json={
            "updated_at": stale["updated_at"],
            "amount_fen": 1,
        }, headers=BASE_HEADERS)
        assert replay.status_code == 409
        assert replay.json()["code"] == "CRM_CONFLICT"
        assert ts(replay.json()["details"]["current_updated_at"]) == ts(patched["updated_at"])


def test_patch_immutable_fields_422(pg_database):
    company_id = seed_company(pg_database)
    with make_client() as client:
        created = client.post("/api/crm/contracts",
                              json=contract_payload(company_id),
                              headers=BASE_HEADERS).json()
        for field, value in (("status", "active"),
                             ("esign_status", "pending"),
                             ("esign_flow_id", "flow-123")):
            resp = client.patch(f"/api/crm/contracts/{created['id']}", json={
                "updated_at": created["updated_at"],
                field: value,
            }, headers=BASE_HEADERS)
            assert resp.status_code == 422, (field, resp.text)
            assert resp.json()["code"] == "CRM_IMMUTABLE_FIELD"
            assert resp.json()["details"]["field"] == field


def test_delete_success_then_404(pg_database):
    company_id = seed_company(pg_database)
    with make_client() as client:
        created = client.post("/api/crm/contracts",
                              json=contract_payload(company_id),
                              headers=BASE_HEADERS).json()
        resp = client.delete(f"/api/crm/contracts/{created['id']}",
                             headers=BASE_HEADERS)
        assert resp.status_code == 204
        row = current_row(pg_database, created["id"])
        assert row["deleted_at"] is not None  # soft delete, row still exists
        after = client.get(f"/api/crm/contracts/{created['id']}",
                           headers=BASE_HEADERS)
        assert after.status_code == 404
        again = client.delete(f"/api/crm/contracts/{created['id']}",
                              headers=BASE_HEADERS)
        assert again.status_code == 404  # already-deleted rows look unknown


def test_delete_cross_org_404(pg_database):
    company_id = seed_company(pg_database)
    with make_client() as client:
        created = client.post("/api/crm/contracts",
                              json=contract_payload(company_id),
                              headers=BASE_HEADERS).json()
        resp = client.delete(f"/api/crm/contracts/{created['id']}",
                             headers=OTHER_ORG_HEADERS)
        assert resp.status_code == 404


def test_permission_stub_403_mechanism():
    """The require_permission check is real (not granted-by-default):
    an identity without the code gets 403 CRM_FORBIDDEN."""
    import crm.services.contract_service  # noqa: F401  (import sanity)
    from crm.deps import Identity, PERM_CONTRACT_WRITE, require_permission
    from crm.errors import CRMError

    bare = Identity(org_id=uuid.uuid4(), site_id=uuid.uuid4(),
                    user_id=uuid.uuid4(), permissions=set())
    with pytest.raises(CRMError) as excinfo:
        require_permission(PERM_CONTRACT_WRITE)(bare)
    assert excinfo.value.status_code == 403
    assert excinfo.value.code == "CRM_FORBIDDEN"
