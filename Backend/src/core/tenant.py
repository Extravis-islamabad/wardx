"""The current tenant (company): where every module takes its DB session and keys from.

Each company has its own database (Backend/TENANCY.md). The request dependency
(src/dependencies/tenant.py), the gateway and the scheduler enter a company's scope;
everything inside asks ``current_tenant()``. Outside any scope it is the default company,
whose database is the main one.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.core.db import session_factory, tenant_session_factory

# Fixed, so the default tenant's rows (keys first of all) kept their id when it became the
# first of several.
DEFAULT_TENANT_ID = uuid.UUID("00000000-0000-0000-0000-000000000001")


@dataclass(frozen=True)
class TenantContext:
    tenant_id: uuid.UUID
    slug: str
    # None: the main database.
    database: str | None = None

    @property
    def is_default(self) -> bool:
        return self.tenant_id == DEFAULT_TENANT_ID

    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        if self.database is None:
            return session_factory()
        return tenant_session_factory(self.database)


DEFAULT_TENANT = TenantContext(tenant_id=DEFAULT_TENANT_ID, slug="default")

_current: ContextVar[TenantContext] = ContextVar("pamx_tenant", default=DEFAULT_TENANT)


def current_tenant() -> TenantContext:
    return _current.get()


def enter_tenant(tenant: TenantContext) -> None:
    """For the rest of this task (a request)."""
    _current.set(tenant)


@contextmanager
def tenant_scope(tenant: TenantContext) -> Iterator[TenantContext]:
    token = _current.set(tenant)
    try:
        yield tenant
    finally:
        _current.reset(token)
