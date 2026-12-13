"""Delivery gates for the contract CRUD + annual contract-number generator.
Fail-closed: any FAIL -> exit 1. Evidence (raw output) is written to evidence/.

gate1: full pytest suite against real PostgreSQL 16 (disposable db via conftest)
       AND total coverage >= 80% parsed from the pytest-cov report.
gate2: alembic upgrade head -> downgrade base -> upgrade head on a scratch
       database (migration must be reversible and re-runnable).
gate3: allocator env contract: CRM_CONTRACT_NO_PREFIX is read from the
       environment at allocation time (default HT) — checked by importing the
       service in a subprocess with the var set and asserting the prefix use
       (documented env override behaves verbatim).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import venv  # noqa: F401 (venv presence sanity, not used directly)
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent
EV = ROOT / "evidence"
EV.mkdir(exist_ok=True)
PY = sys.executable

RESULTS = {}


def run(name, fn):
    ok, detail = fn()
    RESULTS[name] = {"pass": ok, "detail": detail}
    print(("PASS" if ok else "FAIL"), name, "-", detail)
    return ok


def _pytest_coverage() -> tuple[bool, str]:
    cmd = [PY, "-m", "pytest", "-q", "--cov=crm", "--cov-report=term-missing"]
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                          timeout=900, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    out = proc.stdout + proc.stderr
    # E268: scrub local absolute paths out of evidence at write time
    out = out.replace(str(ROOT), "<repo-root>").replace(
        str(ROOT).replace("\\", "/"), "<repo-root>")
    (EV / "pytest_run.txt").write_text(out, encoding="utf-8")
    m = re.search(r"TOTAL\s+\d+\s+\d+\s+(\d+)%", out)
    total = int(m.group(1)) if m else -1
    passed = re.search(r"(\d+) passed", out)
    ok = proc.returncode == 0 and total >= 80
    return ok, (f"exit={proc.returncode} tests_passed={passed.group(1) if passed else '?'} "
                f"coverage_total={total}% (required >=80%)")


def _alembic_roundtrip() -> tuple[bool, str]:
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text

    dbname = "crm_2798_gate_scratch"
    admin_url = os.environ.get("CRM_TEST_ADMIN_URL",
                               "postgresql+psycopg://postgres@127.0.0.1:5433/postgres")
    db_url = f"postgresql+psycopg://postgres@127.0.0.1:5433/{dbname}"
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{dbname}"'))
    admin.dispose()
    try:
        cfg = Config(str(ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "alembic"))
        cfg.set_main_option("sqlalchemy.url", db_url)
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
        engine = create_engine(db_url)
        with engine.connect() as conn:
            tables = {r[0] for r in conn.execute(text(
                "SELECT tablename FROM pg_tables WHERE schemaname='public'"))}
        engine.dispose()
        expected = {"crm_contracts", "crm_contract_no_seq", "crm_companies"}
        missing = expected - tables
        ok = not missing
        return ok, f"upgrade/downgrade/upgrade ok, tables_after={sorted(tables & expected)} missing={sorted(missing)}"
    finally:
        admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)'))
        admin.dispose()


def _env_prefix_contract() -> tuple[bool, str]:
    """CRM_CONTRACT_NO_PREFIX flows into generated numbers (default HT)."""
    code = (
        "import os, json;"
        "os.environ['DATABASE_URL']='postgresql+psycopg://invalid:for-import-only';"
        "from crm.services import contract_service as s;"
        "print(json.dumps({'default': s.contract_prefix()}))"
    )
    env_default = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    env_default.pop("CRM_CONTRACT_NO_PREFIX", None)
    r1 = subprocess.run([PY, "-c", code], cwd=ROOT, capture_output=True,
                        text=True, env=env_default, timeout=120)
    r2 = subprocess.run([PY, "-c", code], cwd=ROOT, capture_output=True,
                        text=True, timeout=120,
                        env={**env_default, "CRM_CONTRACT_NO_PREFIX": "ZB"})
    (EV / "env_prefix_check.txt").write_text(
        f"cmd: python -c <import crm.services.contract_service; print contract_prefix()>\n"
        f"run1 (no env): rc={r1.returncode} out={r1.stdout.strip()}\n"
        f"run2 (CRM_CONTRACT_NO_PREFIX=ZB): rc={r2.returncode} out={r2.stdout.strip()}\n",
        encoding="utf-8")
    ok = r1.returncode == 0 and r2.returncode == 0 and \
        '"default": "HT"' in r1.stdout.replace(" ", " ") and \
        '"default": "ZB"' in r2.stdout
    return ok, f"default=HT observed={r1.returncode == 0}, override=ZB observed={r2.returncode == 0}"


if __name__ == "__main__":
    ok_all = True
    for name, fn in {"gate1": _pytest_coverage,
                     "gate2": _alembic_roundtrip,
                     "gate3": _env_prefix_contract}.items():
        try:
            ok_all = run(name, fn) and ok_all
        except Exception as e:
            RESULTS[name] = {"pass": False, "detail": f"exception: {e}"}
            print("FAIL", name, "exception:", e)
            ok_all = False
    (EV / "gates-results.json").write_text(
        json.dumps(RESULTS, ensure_ascii=False, indent=1), encoding="utf-8")
    print("ALL PASS" if ok_all else "HAS FAIL")
    sys.exit(0 if ok_all else 1)
