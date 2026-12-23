"""Companies (platform.tenants, main database)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select, text

from src.contracts.dto.platform.tenant_dto import TenantDTO
from src.models.platform.tenant import Tenant
from src.repositories.base import BaseRepository


def _to_dto(row: Tenant) -> TenantDTO:
    return TenantDTO(
        id=row.id,
        code=row.code,
        name=row.name,
        database_name=row.database_name,
        state=row.state,
        created_at=row.created_at,
    )


class TenantRepository(BaseRepository):
    async def list(self) -> list[TenantDTO]:
        rows = await self._session.scalars(select(Tenant).order_by(Tenant.created_at, Tenant.code))
        return [_to_dto(r) for r in rows]

    async def get(self, tenant_id: uuid.UUID, *, lock: bool = False) -> TenantDTO | None:
        row = await self._session.get(
            Tenant, tenant_id, with_for_update=lock or None, populate_existing=lock
        )
        return _to_dto(row) if row else None

    async def by_code(self, code: str) -> TenantDTO | None:
        row = await self._session.scalar(select(Tenant).where(Tenant.code == code))
        return _to_dto(row) if row else None

    async def add(self, values: dict[str, Any]) -> TenantDTO:
        row = Tenant(**values)
        self._session.add(row)
        await self._session.flush()
        return _to_dto(row)

    async def update(self, tenant_id: uuid.UUID, changes: dict[str, Any]) -> TenantDTO:
        row = await self._session.get(Tenant, tenant_id)
        for key, value in changes.items():
            setattr(row, key, value)
        await self._session.flush()
        return _to_dto(row)

    async def lock_provisioning(self) -> None:
        """One company is created at a time, across every node."""
        await self._session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext('platform.tenants.provision'))")
        )
