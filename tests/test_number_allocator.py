"""AC2 (50 concurrent creates -> 000001..000050) and AC3 (frozen-time year
rollover resets to 000001), plus org/year isolation boundaries."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import create_engine, text

from tests.helpers import (BASE_HEADERS, contract_payload, fire_one,
                           freeze_clock, make_client, seed_company)


def _seq_last_no(db_url: str, org_id: str, year: int) -> int | None:
    engine = create_engine(db_url)
    with engine.connect() as conn:
        row = conn.execute(text(
            "SELECT last_no FROM crm_contract_no_seq"
            " WHERE org_id = :org AND year = :year"
        ), {"org": org_id, "year": year}).scalar_one_or_none()
    engine.dispose()
    return row


def test_fifty_concurrent_creates_yield_gapless_sequence(pg_database, monkeypatch):
    """AC2: 50 concurrent POSTs on one org/year produce 50 unique numbers
    whose 6-digit sequences are exactly 000001..000050."""
    company_id = seed_company(pg_database)
    freeze_clock(monkeypatch, 2026, month=6, day=15)

    body = contract_payload(company_id)

    def fire(_i: int) -> tuple[int, str]:
        resp = fire_one(body, BASE_HEADERS)
        assert resp.status_code == 201, resp.text
        return resp.status_code, resp.json()["contract_no"]

    with ThreadPoolExecutor(max_workers=50) as pool:
        results = list(pool.map(fire, range(50)))

    assert all(status == 201 for status, _ in results)
    numbers = [no for _, no in results]
    assert len(set(numbers)) == 50, "duplicate contract numbers under concurrency"
    sequences = sorted(no.rsplit("-", 1)[1] for no in numbers)
    assert sequences == [f"{i:06d}" for i in range(1, 51)]
    assert _seq_last_no(pg_database, BASE_HEADERS["X-Org-Id"], 2026) == 50


def test_year_rollover_resets_sequence(pg_database, monkeypatch):
    """AC3: frozen clock 2026-12-31 allocates ...2026-000001; advancing the
    clock to 2027-01-01 resets to ...2027-000001 with a new seq row."""
    company_id = seed_company(pg_database)
    freeze_clock(monkeypatch, 2026, month=12, day=31, hour=23, minute=59,
                 second=59)
    with make_client() as client:
        before = client.post("/api/crm/contracts",
                             json=contract_payload(company_id),
                             headers=BASE_HEADERS).json()
        assert before["contract_no"] == "HT-2026-000001"

        freeze_clock(monkeypatch, 2027, month=1, day=1, hour=0, minute=0,
                     second=0)
        after = client.post("/api/crm/contracts",
                            json=contract_payload(company_id),
                            headers=BASE_HEADERS).json()

    assert after["contract_no"] == "HT-2027-000001"
    assert _seq_last_no(pg_database, BASE_HEADERS["X-Org-Id"], 2026) == 1
    assert _seq_last_no(pg_database, BASE_HEADERS["X-Org-Id"], 2027) == 1


def test_year_comes_from_clock_not_payload(pg_database, monkeypatch):
    """Boundary: sign_date in 2025 with a 2026 clock must still allocate a
    2026 number — the year is the clock's, never the payload's."""
    company_id = seed_company(pg_database)
    freeze_clock(monkeypatch, 2026, month=3, day=1)

    with make_client() as client:
        resp = client.post("/api/crm/contracts", json=contract_payload(
            company_id, sign_date="2025-11-30"), headers=BASE_HEADERS)
    assert resp.status_code == 201, resp.text
    assert resp.json()["contract_no"].startswith("HT-2026-")


def test_different_orgs_have_independent_counters(pg_database, monkeypatch):
    company_id = seed_company(pg_database)
    other_company = seed_company(pg_database, org_id="00000000-0000-4000-8000-00000000000a")
    freeze_clock(monkeypatch, 2026, month=3, day=1)

    with make_client() as client:
        first_a = client.post("/api/crm/contracts",
                              json=contract_payload(company_id),
                              headers=BASE_HEADERS).json()
        first_b = client.post("/api/crm/contracts",
                              json=contract_payload(other_company),
                              headers={
                                  "X-Org-Id": "00000000-0000-4000-8000-00000000000a",
                                  "X-Site-Id": BASE_HEADERS["X-Site-Id"],
                                  "X-User-Id": BASE_HEADERS["X-User-Id"],
                              }).json()
    assert first_a["contract_no"] == "HT-2026-000001"
    assert first_b["contract_no"] == "HT-2026-000001"  # independent counter
