"""Shared test helpers: app client, seed company, frozen clock, payload
factory. All data fictional per the ticket."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timezone

import httpx
from sqlalchemy import create_engine, text

BASE_HEADERS = {
    "X-Org-Id": "00000000-0000-4000-8000-000000000001",
    "X-Site-Id": "00000000-0000-4000-8000-000000000002",
    "X-User-Id": "00000000-0000-4000-8000-000000000003",
}
OTHER_ORG_HEADERS = {
    "X-Org-Id": "00000000-0000-4000-8000-00000000000a",
    "X-Site-Id": "00000000-0000-4000-8000-000000000002",
    "X-User-Id": "00000000-0000-4000-8000-000000000003",
}


def make_client():
    """Sync test client (starlette portal over ASGI) for sequential tests."""
    from starlette.testclient import TestClient
    from crm.app import app
    return TestClient(app)


def fire_one(json_body: dict, headers: dict) -> httpx.Response:
    """One-shot request in its own event loop + ASGI transport: used by the
    50-thread concurrency test so DB transactions truly race on the row
    lock (sync endpoints run in the anyio threadpool per loop)."""
    import asyncio
    from crm.app import app

    async def _one() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport,
                                     base_url="http://test") as client:
            return await client.post("/api/crm/contracts", json=json_body,
                                     headers=headers)

    return asyncio.run(_one())


def seed_company(db_url: str, org_id: str = BASE_HEADERS["X-Org-Id"],
                 name: str = "星桥会展服务有限公司",
                 uscc: str = "91330100MA2FAKE00X1") -> str:
    """Insert a fictional company row (integration stub data) and return its id."""
    engine = create_engine(db_url)
    company_id = str(uuid.uuid4())
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO crm_companies (id, org_id, site_id, name, uscc,"
            " created_at, created_by, updated_at)"
            " VALUES (:id, :org, :site, :name, :uscc, now(), :by, now())"
        ), {"id": company_id, "org": org_id,
            "site": BASE_HEADERS["X-Site-Id"], "name": name, "uscc": uscc,
            "by": BASE_HEADERS["X-User-Id"]})
    engine.dispose()
    return company_id


def contract_payload(company_id: str, **overrides) -> dict:
    payload = {
        "company_id": company_id,
        "party_a_name": "会员空间平台运营主体（虚构）",
        "party_a_uscc": "91330100MA2FAKE00A1",
        "amount_fen": 1280000,
        "sign_date": "2026-06-15",
        "start_date": "2026-07-01",
        "end_date": "2027-06-30",
    }
    payload.update(overrides)
    return payload


def seed_contract_direct(db_url: str, org_id: str, status: str,
                         esign_status: str,
                         company_id: str | None = None) -> str:
    """Seed a contract row directly (status/esign flow states that no POST
    path can produce yet — the status-flow ticket owns those transitions)."""
    engine = create_engine(db_url)
    contract_id = str(uuid.uuid4())
    with engine.begin() as conn:
        conn.execute(text(
            "INSERT INTO crm_contracts (id, org_id, site_id, company_id,"
            " contract_no, party_a_name, party_a_uscc, party_b_name,"
            " party_b_uscc, amount_fen, sign_date, start_date, end_date,"
            " status, esign_status, created_at, created_by, updated_at)"
            " VALUES (:id, :org, :site, :co, :no, :pan, :pau, :pbn, :pbu,"
            " :amt, :sd, :st, :ed, :status, :esign, now(), :by, now())"
        ), {"id": contract_id, "org": org_id,
            "site": BASE_HEADERS["X-Site-Id"],
            "co": company_id or str(uuid.uuid4()),
            "no": f"HT-2026-{contract_id[:6].replace('-', '0')}",
            "pan": "甲方（虚构）", "pau": "91330100MA2FAKE00A1",
            "pbn": "乙方（虚构）", "pbu": "91330100MA2FAKE00B2",
            "amt": 100000, "sd": date(2026, 6, 15),
            "st": date(2026, 7, 1), "ed": date(2027, 6, 30),
            "status": status, "esign": esign_status,
            "by": BASE_HEADERS["X-User-Id"]})
    engine.dispose()
    return contract_id


def freeze_clock(monkeypatch, year: int, month: int = 6, day: int = 15,
                 hour: int = 12, minute: int = 0, second: int = 0) -> None:
    """Freeze the service clock (the frozen-time rollover test moves it)."""
    import crm.services.contract_service as svc

    frozen = datetime(year, month, day, hour, minute, second,
                      tzinfo=timezone.utc)
    monkeypatch.setattr(svc, "utc_now", lambda: frozen)


def current_row(db_url: str, contract_id: str) -> dict:
    engine = create_engine(db_url)
    with engine.connect() as conn:
        row = conn.execute(text(
            "SELECT contract_no, status, esign_status, deleted_at,"
            " party_b_name, party_b_uscc, updated_at"
            " FROM crm_contracts WHERE id = :id"
        ), {"id": contract_id}).mappings().one()
    engine.dispose()
    return dict(row)
