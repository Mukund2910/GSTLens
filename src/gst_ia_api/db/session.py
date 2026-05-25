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
