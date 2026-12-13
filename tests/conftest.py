"""Test fixtures.

Real PostgreSQL 16 (per the ticket's unified conventions): a disposable
database is created per test session, migrations run via Alembic
(`alembic upgrade head` — never Base.metadata.create_all), and tables are
truncated between tests. No SQLite fallback anywhere.

crm.db reads DATABASE_URL at import time; the autouse session fixture sets it
before any test module imports the app, so the app always talks to the
disposable test database.
"""
from __future__ import annotations

import os

import pytest

TEST_DB_NAME = "crm_2798_test"
ADMIN_URL = os.environ.get(
    "CRM_TEST_ADMIN_URL",
    "postgresql+psycopg://postgres@127.0.0.1:5433/postgres",
)
TEST_DB_URL = os.environ.get(
    "DATABASE_URL",
    f"postgresql+psycopg://postgres@127.0.0.1:5433/{TEST_DB_NAME}",
)


def _create_database(admin_url: str, dbname: str) -> None:
    from sqlalchemy import create_engine, text

    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{dbname}"'))
    admin.dispose()


def _drop_database(admin_url: str, dbname: str) -> None:
    from sqlalchemy import create_engine, text

    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{dbname}" WITH (FORCE)'))
    admin.dispose()


def _run_migrations(db_url: str) -> None:
    from alembic import command
    from alembic.config import Config

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cfg = Config(os.path.join(repo_root, "alembic.ini"))
    cfg.set_main_option("script_location",
                        os.path.join(repo_root, "alembic"))
    cfg.set_main_option("sqlalchemy.url", db_url)
    command.upgrade(cfg, "head")


@pytest.fixture(scope="session", autouse=True)
def pg_database():
    dbname = TEST_DB_URL.rsplit("/", 1)[-1]
    _create_database(ADMIN_URL, dbname)
    os.environ["DATABASE_URL"] = TEST_DB_URL
    _run_migrations(TEST_DB_URL)
    yield TEST_DB_URL
    _drop_database(ADMIN_URL, dbname)


@pytest.fixture(autouse=True)
def _truncate_tables(pg_database):
    """Each test starts from empty tables (allocator + contracts + companies)."""
    from sqlalchemy import create_engine, text

    engine = create_engine(pg_database)
    with engine.begin() as conn:
        for table in ("crm_contracts", "crm_contract_no_seq", "crm_companies"):
            conn.execute(text(f"TRUNCATE TABLE {table}"))
    yield
    engine.dispose()
