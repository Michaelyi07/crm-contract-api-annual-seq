# CRM Contract CRUD API & Annual Contract-Number Generator — S2-CRM-015

Contract create/read/update/delete endpoints plus the per-org, per-year
contract-number allocator for a membership-space platform CRM.
FastAPI + SQLAlchemy 2 + Alembic + PostgreSQL 16. All data fictional; no real
personal or enterprise information; no client name anywhere.

## Endpoint table (the four ticketed routes)

| Method | Path | Purpose | Permission (stub) | Success | Typed failures |
|---|---|---|---|---|---|
| POST | `/api/crm/contracts` | Create a contract (auto or manual number) | `crm.contract.write` | 201 | 409 `CRM_CONTRACT_NO_TAKEN` (manual duplicate); 404 `CRM_COMPANY_NOT_FOUND` (stub company missing); 422 `CRM_VALIDATION_ERROR` |
| GET | `/api/crm/contracts/{id}` | Read one live contract | `crm.contract.read` | 200 | 404 `CRM_CONTRACT_NOT_FOUND` (unknown / deleted / cross-org) |
| PATCH | `/api/crm/contracts/{id}` | Partial update; body carries `updated_at` as the optimistic-lock token | `crm.contract.write` | 200 | 409 `CRM_CONFLICT` (stale `updated_at`, `details.current_updated_at` carries the server value); 422 `CRM_IMMUTABLE_FIELD` (any of `status` / `esign_status` / `esign_flow_id`); 404 |
| DELETE | `/api/crm/contracts/{id}` | Soft delete (`deleted_at` set) | `crm.contract.delete` | 204 | 409 `CRM_CONTRACT_DELETE_BLOCKED` (only `status=draft` AND `esign_status=not_started` may be deleted); 404 |

Every error body follows `{code, message, details}` — FastAPI's own 422s are
reshaped by the `RequestValidationError` handler; extra-forbidden PATCH keys
on the three immutable fields get the dedicated `CRM_IMMUTABLE_FIELD` code.

## Contract-number allocator (ticketed)

- Auto numbers: `{prefix}-{year}-{6-digit sequence}` → e.g. `HT-2026-000001`.
- Prefix: environment variable `CRM_CONTRACT_NO_PREFIX` (default `HT`),
  read at allocation time — the override applies verbatim (gate3 checks it).
- Year: from the server clock, never from the request payload (frozen-time
  rollover test: `HT-2026-000001` then `HT-2027-000001` after the clock
  advances; a fresh `crm_contract_no_seq` row appears for 2027).
- Counters live in `crm_contract_no_seq(org_id, year, last_no)` (migration
  `alembic/versions/0001_contracts_and_no_seq.py`). The allocator runs
  `INSERT ... ON CONFLICT (org_id, year) DO NOTHING` and then takes a
  `SELECT ... FOR UPDATE` row lock on the (org, year) row **inside the same
  transaction that inserts the contract**:
  - concurrent creates on the same org/year serialise on the row lock;
  - different orgs/years lock different rows and never block each other;
  - a rolled-back transaction never consumes a number (the counter update
    commits atomically with the contract insert);
  - the first-allocation race is decided by the unique PK + ON CONFLICT, no
    exception path involved.
- Manually supplied `contract_no` is create-only and checked for uniqueness
  within the org (live rows); duplicates get 409 `CRM_CONTRACT_NO_TAKEN`.
  Uniqueness among live rows is additionally enforced by the partial unique
  index `uq_crm_contracts_org_contract_no ON (org_id, contract_no) WHERE
  deleted_at IS NULL`.

## Party-b snapshot rule

When the create payload omits `party_b_name` and/or `party_b_uscc`, the
current values of the company row (`company_id`) are snapshotted into the
contract at creation time; fields that are sent win over the snapshot.

Field-list wording note (ticket wording is read verbatim first): in the
ticket's field list "company_id、opportunity_id 可选", the 可选 qualifier
attaches to `opportunity_id` — `company_id` is treated as required, because
the party-b snapshot rule presupposes an existing company row to read from;
a POST without a resolvable company fails with 404 `CRM_COMPANY_NOT_FOUND`.
This interpretation is stated here so the reviewer can verify against the
ticket text directly.

## Unified conventions applied

- Business tables `crm_contracts` / `crm_companies` carry the unified ticket
  columns: `id (UUID), org_id, site_id, created_at, created_by, updated_at,
  deleted_at` (soft delete). `crm_contract_no_seq` is a technical allocator
  table keyed `(org_id, year)` with its own `updated_at`.
- `amount_fen` stored as integer cents (`BigInteger`, CHECK >= 0).
- Configuration and secrets exclusively from environment variables:
  `DATABASE_URL`, `CRM_CONTRACT_NO_PREFIX`. No secrets in code.
- No third-party SDK that sends data overseas; no SQLite fallback — tests run
  against a real, disposable PostgreSQL 16.

## Integration points (stubs to swap when siblings land)

| Stub | What it does | How S2-* will replace it |
|---|---|---|
| `crm/deps.py` (`get_identity`, `require_permission`) | Reads `X-Org-Id` / `X-Site-Id` / `X-User-Id` headers (fictional defaults when absent); grants all three permission codes but the `require_permission` check itself is real (403 `CRM_FORBIDDEN` when missing) | S2-IAM replaces this module; route wiring (`Depends(require_permission(...))`) stays unchanged |
| `crm/models.py` `CrmCompany` + `crm_companies` table | Minimal fictional company store so the party-b snapshot has a source | The companies ticket's real table replaces it; `contract_service._snapshot_party_b` is the single lookup to re-point |

## Run & test

```bash
# PostgreSQL 16 must be reachable (default admin URL below); DATABASE_URL
# is set by the test session to a disposable database.
python -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m pytest -q                       # 19 tests
.venv/Scripts/python -m pytest -q --cov=crm --cov-report=term-missing
.venv/Scripts/python verify_gates.py                    # 3 gates, exit 0 = all pass
```

Migration (Alembic, real PG16 — verified upgrade → downgrade → upgrade):

```bash
alembic upgrade head
```

Gate evidence (raw outputs) lives in `evidence/`: `pytest_run.txt` (suite +
coverage: 19 passed, TOTAL 99%), `env_prefix_check.txt`,
`gates-results.json`.

## Acceptance-criteria mapping

1. **All endpoints have success and failure test cases, pytest passes,
   coverage ≥80%** → `tests/test_contracts_crud.py` (success/failure per
   endpoint incl. 409 no-taken, 404 cross-org/deleted, 409 stale write,
   422 immutable, 404 company missing, 403 permission mechanism);
   gate1 asserts exit 0 and coverage TOTAL ≥ 80 (actual 99%).
2. **50 concurrent creates → 50 unique consecutive numbers** →
   `tests/test_number_allocator.py::test_fifty_concurrent_creates_yield_
   gapless_sequence` fires 50 concurrent POSTs (real row locks on PG16);
   asserts all 201, `len(set(numbers)) == 50`, sorted 6-digit sequences ==
   `000001..000050`, and `crm_contract_no_seq.last_no == 50`.
3. **Year rollover resets to 000001 (frozen time)** →
   `test_year_rollover_resets_sequence` freezes the clock at 2026-12-31
   23:59:59 then advances to 2027-01-01: `HT-2026-000001` → `HT-2027-000001`,
   new seq row for 2027. `test_year_comes_from_clock_not_payload` pins the
   boundary (payload dates never influence the year).
4. **DELETE with `esign_status=pending` returns 409** →
   `tests/test_delete_guard.py::test_delete_pending_esign_409_and_row_
   untouched` asserts 409 `CRM_CONTRACT_DELETE_BLOCKED` with `deleted_at`
   still NULL on re-read; sibling tests cover `not_started → 204`, non-draft
   → 409, signed → 409, cross-org → 404, repeat-delete → 404.
