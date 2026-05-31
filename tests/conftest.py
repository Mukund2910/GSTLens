"""Test-suite fixtures.

Provides a SQLite-backed test database so the API/worker tests can exercise
real SQLAlchemy queries without requiring a running Postgres. The session
factories in gst_ia_api.db.session are rebuilt to point at an aiosqlite URL,
and the Postgres-only column types (UUID, JSONB, ARRAY) are taught to compile
to SQLite-compatible storage. Schema is created once per test session.
"""
from __future__ import annotations

import os
import asyncio
import importlib
import uuid as _uuid

# ── Force SQLite for the entire test session, before any production import ──
os.environ['GSTIA_DATABASE_URL'] = 'sqlite+aiosqlite:///:memory:?cache=shared'

# Test JWT secret used by HS256 tokens issued via gst_ia_api.auth.create_access_token
os.environ.setdefault('JWT_SECRET_KEY', 'dev_secret_change_in_production')

# Quiet down chatty libraries during tests
os.environ.setdefault('GSTIA_GOOGLE_API_KEY', '')

# ── Register cross-DB column-type fallbacks (run before models are imported) ─

from sqlalchemy import event, types as sa_types
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.ext.compiler import compiles


@compiles(UUID, 'sqlite')
def _uuid_sqlite(element, compiler, **kw):     # noqa: ARG001
    return 'CHAR(36)'


@compiles(JSONB, 'sqlite')
def _jsonb_sqlite(element, compiler, **kw):    # noqa: ARG001
    return 'TEXT'


@compiles(ARRAY, 'sqlite')
def _array_sqlite(element, compiler, **kw):    # noqa: ARG001
    return 'TEXT'


# ── Schema setup (one-time, sync) ────────────────────────────────────────────

import pytest
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine


def _build_test_engine_pair():
    """Create a shared in-memory SQLite engine pair (async + sync) and create
    the schema once. Subsequent calls reuse the same engines so all tests in a
    session see the same rows.
    """
    sync_url = 'sqlite:///file:gstia_test_db?mode=memory&cache=shared&uri=true'
    async_url = 'sqlite+aiosqlite:///file:gstia_test_db?mode=memory&cache=shared&uri=true'

    sync_engine = create_engine(sync_url, future=True)
    async_engine = create_async_engine(async_url, future=True)

    # Register PostgreSQL functions used in server_default expressions
    # so SQLite can execute the same DDL/DML the production models declare.
    import datetime as _dt
    import sqlite3

    @event.listens_for(sync_engine, 'connect')
    def _register_sync_funcs(dbapi_conn, _conn_record):
        try:
            dbapi_conn.create_function('now', 0, lambda: _dt.datetime.now(_dt.timezone.utc).isoformat())
        except (AttributeError, sqlite3.OperationalError):
            pass

    @event.listens_for(async_engine.sync_engine, 'connect')
    def _register_async_funcs(dbapi_conn, _conn_record):
        try:
            dbapi_conn.create_function('now', 0, lambda: _dt.datetime.now(_dt.timezone.utc).isoformat())
        except (AttributeError, sqlite3.OperationalError):
            pass

    from gst_ia_api.db.models import Base
    Base.metadata.create_all(sync_engine)

    return sync_engine, async_engine


_SYNC_ENGINE = None
_ASYNC_ENGINE = None


def _patch_sessions():
    """Replace gst_ia_api.db.session factories with ones backed by the
    in-memory SQLite engine. Idempotent."""
    global _SYNC_ENGINE, _ASYNC_ENGINE
    if _SYNC_ENGINE is not None and _ASYNC_ENGINE is not None:
        return

    _SYNC_ENGINE, _ASYNC_ENGINE = _build_test_engine_pair()

    from sqlalchemy.orm import sessionmaker
    sync_factory = sessionmaker(_SYNC_ENGINE, expire_on_commit=False)
    async_factory = async_sessionmaker(_ASYNC_ENGINE, expire_on_commit=False)

    from contextlib import asynccontextmanager, contextmanager

    @asynccontextmanager
    async def _fake_get_write_session():
        async with async_factory() as session:
            yield session

    @asynccontextmanager
    async def _fake_get_session(*, query_name: str = ''):     # noqa: ARG001
        async with async_factory() as session:
            yield session

    @contextmanager
    def _fake_get_sync_session():
        session = sync_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    import gst_ia_api.db.session as sess_mod
    sess_mod.get_write_session = _fake_get_write_session
    sess_mod.get_session = _fake_get_session
    sess_mod.get_sync_session = _fake_get_sync_session
    # Clear cached factories so any internal call falls through to our overrides
    sess_mod._write_factory = None
    sess_mod._read_factory = None
    sess_mod._sync_factory_inst = None


# Patch the sessions at conftest import-time so every test sees the fakes.
_patch_sessions()


@pytest.fixture(autouse=True)
def _reset_db():
    """Truncate every table before each test for isolation."""
    from gst_ia_api.db.models import Base
    if _SYNC_ENGINE is None:
        return
    with _SYNC_ENGINE.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(table.delete())
    yield


@pytest.fixture(autouse=True)
def _reset_webhook_registrations():
    """Clear in-memory webhook registrations between tests."""
    try:
        from gst_ia_api.routers.webhooks import _registrations
        _registrations.clear()
    except Exception:
        pass
    yield


# ── Replace the analyse_document background task with a no-op ────────────────
# In production the task is queued via FastAPI BackgroundTasks and runs after
# the HTTP response is returned. Starlette's TestClient waits for those tasks
# to finish before unblocking the call, so a real run would (a) try to access
# Firebase storage and (b) execute the full LangGraph pipeline — neither of
# which the API-level tests care about. Replacing it with a trivial sync stub
# lets POST /jobs return immediately.

def _noop_analyse_document(job_id: str, job_params: dict) -> dict:    # noqa: ARG001
    return {'status': 'queued', 'job_id': job_id}


import gst_ia_worker.tasks as _tasks_mod
_tasks_mod.analyse_document = _noop_analyse_document
