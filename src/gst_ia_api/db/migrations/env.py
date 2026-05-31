"""Alembic environment script.

Resolves the SQLAlchemy URL from the GSTIA settings (env var or .env file)
so migrations target the same database the application uses.

Online mode runs migrations with a live connection; offline mode emits the
DDL as SQL.
"""
from __future__ import annotations

import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

# Make `src/` importable so we can reach the production models.
_REPO_ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(_REPO_ROOT / 'src'))

from gst_ia_api.db.models import Base   # noqa: E402

# Allow migrations to be applied to SQLite (for CI / `alembic check` against an
# ephemeral DB). Production targets Postgres, so these handlers are no-ops there.
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID   # noqa: E402
from sqlalchemy.ext.compiler import compiles   # noqa: E402


@compiles(UUID, 'sqlite')
def _uuid_sqlite(element, compiler, **kw):     # noqa: ARG001
    return 'CHAR(36)'


@compiles(JSONB, 'sqlite')
def _jsonb_sqlite(element, compiler, **kw):    # noqa: ARG001
    return 'TEXT'


@compiles(ARRAY, 'sqlite')
def _array_sqlite(element, compiler, **kw):    # noqa: ARG001
    return 'TEXT'


config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _resolve_db_url() -> str:
    """Prefer GSTIA_DATABASE_URL (the production config), fall back to alembic.ini."""
    url = os.environ.get('GSTIA_DATABASE_URL') or config.get_main_option('sqlalchemy.url')
    if url and url.startswith('postgresql+asyncpg://'):
        # Alembic uses sync drivers; translate the async URL to its sync equivalent.
        url = url.replace('postgresql+asyncpg://', 'postgresql+psycopg2://')
    return url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (emits SQL without a connection)."""
    url = _resolve_db_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={'paramstyle': 'named'},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode (against a live database)."""
    cfg = config.get_section(config.config_ini_section) or {}
    cfg['sqlalchemy.url'] = _resolve_db_url()
    connectable = engine_from_config(
        cfg, prefix='sqlalchemy.', poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
