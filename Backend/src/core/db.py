"""Async engines and sessions: the main database, and one per other company (tenant).

Services own their transactions: they call ``session.commit()`` when a unit of
work is complete. A session that leaves a request uncommitted is rolled back.

Code asks ``current_tenant().session_factory()`` (src/core/tenant.py) for its sessions;
``session_factory`` here is the main database whatever the tenant, for the platform's own
tables.
"""

from __future__ import annotations

from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

# Companies' pools are small: many of them share one database server.
_TENANT_POOL_SIZE = 3
_TENANT_POOL_OVERFLOW = 7

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None
_tenants: dict[str, tuple[AsyncEngine, async_sessionmaker[AsyncSession]]] = {}


def init_engine(url: str, pool_size: int = 10) -> AsyncEngine:
    global _engine, _sessionmaker
    _engine = create_async_engine(
        url, pool_size=pool_size, max_overflow=pool_size, pool_pre_ping=True
    )
    _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def get_engine() -> AsyncEngine:
    if _engine is None:
        raise RuntimeError("database engine not initialised")
    return _engine


def session_factory() -> async_sessionmaker[AsyncSession]:
    if _sessionmaker is None:
        raise RuntimeError("database engine not initialised")
    return _sessionmaker


def _tenant(database: str) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    if database not in _tenants:
        engine = create_async_engine(
            make_url(get_engine().url).set(database=database),
            pool_size=_TENANT_POOL_SIZE,
            max_overflow=_TENANT_POOL_OVERFLOW,
            pool_pre_ping=True,
        )
        _tenants[database] = (engine, async_sessionmaker(engine, expire_on_commit=False))
    return _tenants[database]


def tenant_engine(database: str) -> AsyncEngine:
    """The engine of another database on the main database's server, opened on first use."""
    return _tenant(database)[0]


def tenant_session_factory(database: str) -> async_sessionmaker[AsyncSession]:
    return _tenant(database)[1]


async def dispose_engine() -> None:
    global _engine, _sessionmaker
    for engine, _ in _tenants.values():
        await engine.dispose()
    _tenants.clear()
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _sessionmaker = None
