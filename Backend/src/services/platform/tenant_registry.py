"""Which companies exist, kept in memory and re-read every few seconds.

Every request looks its company up here, so it cannot be a query each time. A change made on
another node (a company added or suspended) is seen within ``TTL_SECONDS``; one made on this
node, at once.
"""

from __future__ import annotations

import asyncio
import time
import uuid

from src.contracts.dto.platform.tenant_dto import TenantDTO
from src.core.db import session_factory
from src.core.tenant import DEFAULT_TENANT_ID, TenantContext
from src.repositories.platform.tenant_repository import TenantRepository

TTL_SECONDS = 10.0


class TenantRegistry:
    def __init__(self) -> None:
        self._tenants: list[TenantDTO] = []
        self._read_at: float | None = None
        self._lock = asyncio.Lock()
        # Companies whose database could not be brought up to date on this node.
        self._blocked: set[uuid.UUID] = set()

    def invalidate(self) -> None:
        self._read_at = None

    def reset(self) -> None:
        self.__init__()

    def block(self, tenant_id: uuid.UUID) -> None:
        self._blocked.add(tenant_id)

    def unblock(self, tenant_id: uuid.UUID) -> None:
        self._blocked.discard(tenant_id)

    async def _all(self) -> list[TenantDTO]:
        if self._stale():
            async with self._lock:
                if self._stale():
                    async with session_factory()() as session:
                        self._tenants = await TenantRepository(session).list()
                    self._read_at = time.monotonic()
        return self._tenants

    def _stale(self) -> bool:
        return self._read_at is None or time.monotonic() - self._read_at > TTL_SECONDS

    async def active(self) -> list[TenantDTO]:
        return [t for t in await self._all() if t.is_active and t.id not in self._blocked]

    async def by_id(self, tenant_id: uuid.UUID) -> TenantDTO | None:
        """An active company, or None."""
        return next((t for t in await self.active() if t.id == tenant_id), None)

    async def by_code(self, code: str) -> TenantDTO | None:
        """An active company, or None. The code is what people type to sign in."""
        code = code.strip().lower()
        return next((t for t in await self.active() if t.code == code), None)

    async def contexts(self) -> list[TenantContext]:
        return [t.context() for t in await self.active()]

    async def has_several(self) -> bool:
        return any(t.id != DEFAULT_TENANT_ID for t in await self.active())


registry = TenantRegistry()
