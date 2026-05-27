"""SQLAlchemy async session factory with primary/replica read routing.

Analytics queries (REPLICA_QUERIES list) use the read replica.
All writes and non-listed queries use the primary.

Usage:
    async with get_session(query_name='get_audit_export') as session:
        result = await session.execute(...)

    async with get_write_session() as session:
        session.add(job)
        await session.commit()
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from gst_ia_core.config import GSTIASettings

# Queries that should be routed to the read replica (analytics / large scans)
REPLICA_QUERIES: frozenset[str] = frozenset({
    'get_vendor_trend',
    'get_itc_trend_report',
    'get_client_dashboard',
    'get_audit_export',
})

_settings: Optional[GSTIASettings] = None
_write_factory: Optional[async_sessionmaker[AsyncSession]] = None
_read_factory:  Optional[async_sessionmaker[AsyncSession]] = None


def _get_settings() -> GSTIASettings:
    global _settings
    if _settings is None:
        _settings = GSTIASettings()
    return _settings


def _build_write_factory() -> async_sessionmaker[AsyncSession]:
    s = _get_settings()
    engine = create_async_engine(
        s.database_url,
        pool_size=s.db_pool_size,        # 20
        max_overflow=s.db_max_overflow,  # 10
        pool_timeout=30,
        pool_pre_ping=True,
        echo=False,
    )
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _build_read_factory() -> async_sessionmaker[AsyncSession]:
    s = _get_settings()
    replica_url = s.database_url_replica or s.database_url
    engine = create_async_engine(
        replica_url,
        pool_size=10,
        max_overflow=5,
        pool_pre_ping=True,
        echo=False,
    )
    return async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


def _write() -> async_sessionmaker[AsyncSession]:
    global _write_factory
    if _write_factory is None:
        _write_factory = _build_write_factory()
    return _write_factory


def _read() -> async_sessionmaker[AsyncSession]:
    global _read_factory
    if _read_factory is None:
        _read_factory = _build_read_factory()
    return _read_factory


@asynccontextmanager
async def get_session(*, query_name: str = '') -> AsyncIterator[AsyncSession]:
    """Yield a session routed to the replica for analytics, primary otherwise."""
    factory = _read() if query_name in REPLICA_QUERIES else _write()
    async with factory() as session:
        yield session


@asynccontextmanager
async def get_write_session() -> AsyncIterator[AsyncSession]:
    """Always yield a primary (write) session."""
    async with _write()() as session:
        yield session


async def set_tenant_context(session: AsyncSession, tenant_id: str) -> None:
    """Set the PostgreSQL session variable for RLS enforcement.

    Must be called inside a transaction before any DML or SELECT on RLS-protected
    tables. The SET LOCAL ensures the variable is scoped to the current transaction.

    Tables with RLS enabled (PRD Section 16.1):
      analysis_jobs, vendor_history, vendor_risk_scores, notice_embeddings, audit_events

    Policy: tenant_id = current_setting('app.tenant_id')::uuid
    """
    from sqlalchemy import text as sa_text
    await session.execute(sa_text(f"SET LOCAL app.tenant_id = '{tenant_id}'"))


def build_rls_sql(tenant_id: str) -> str:
    """Return the SQL statement that sets the RLS tenant context.

    Exposed for unit-testing without a live DB connection.
    """
    return f"SET LOCAL app.tenant_id = '{tenant_id}'"


# ── Synchronous session (for BackgroundTask threads) ──────────────────────────

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

_sync_factory_inst: Optional[sessionmaker] = None  # type: ignore[type-arg]


def _sync_url(url: str) -> str:
    url = url.replace('postgresql+asyncpg://', 'postgresql+psycopg2://')
    url = url.replace('?ssl=require', '?sslmode=require')
    url = url.replace('&ssl=require', '&sslmode=require')
    url = url.replace('?ssl=true', '?sslmode=require')
    url = url.replace('&ssl=true', '&sslmode=require')
    return url


def _sync_factory() -> sessionmaker:  # type: ignore[type-arg]
    global _sync_factory_inst
    if _sync_factory_inst is None:
        s = _get_settings()
        engine = create_engine(
            _sync_url(s.database_url),
            pool_size=5,
            pool_pre_ping=True,
        )
        _sync_factory_inst = sessionmaker(engine, expire_on_commit=False)
    return _sync_factory_inst


@contextmanager
def get_sync_session() -> Iterator[Session]:
    """Yield a synchronous write session — safe to call from non-async threads."""
    factory = _sync_factory()
    session: Session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
