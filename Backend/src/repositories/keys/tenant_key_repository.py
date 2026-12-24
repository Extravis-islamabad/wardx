"""Wrapped tenant keys (keystore.tenant_keys). A trigger forbids deletes and edits, except
wrapping a key again under a new master key."""

from __future__ import annotations

import uuid

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.contracts.dto.keys.tenant_key_dto import TenantKeyDTO
from src.keys.provider import WrappedKey
from src.models import TenantKey, utcnow
from src.repositories.base import BaseRepository


def _to_dto(row: TenantKey) -> TenantKeyDTO:
    return TenantKeyDTO(
        id=row.id,
        tenant_id=row.tenant_id,
        purpose=row.purpose,
        version=row.version,
        state=row.state,
        kek_id=row.kek_id,
        wrapped_key=row.wrapped_key,
        wrap_nonce=row.wrap_nonce,
        created_at=row.created_at,
    )


class TenantKeyRepository(BaseRepository):
    async def get_active(self, tenant_id: uuid.UUID, purpose: str) -> TenantKeyDTO | None:
        row = await self._session.scalar(
            select(TenantKey).where(
                TenantKey.tenant_id == tenant_id,
                TenantKey.purpose == purpose,
                TenantKey.state == "active",
            )
        )
        return _to_dto(row) if row else None

    async def get_version(
        self, tenant_id: uuid.UUID, purpose: str, version: int
    ) -> TenantKeyDTO | None:
        row = await self._session.scalar(
            select(TenantKey).where(
                TenantKey.tenant_id == tenant_id,
                TenantKey.purpose == purpose,
                TenantKey.version == version,
            )
        )
        return _to_dto(row) if row else None

    async def insert_first(
        self,
        *,
        tenant_id: uuid.UUID,
        purpose: str,
        kek_id: str,
        wrapped_key: bytes,
        wrap_nonce: bytes,
    ) -> None:
        """Insert version 1 as active unless another process already did."""
        await self._session.execute(
            insert(TenantKey)
            .values(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                purpose=purpose,
                version=1,
                state="active",
                kek_id=kek_id,
                wrapped_key=wrapped_key,
                wrap_nonce=wrap_nonce,
            )
            .on_conflict_do_nothing()
        )

    async def of_tenant(self, tenant_id: uuid.UUID) -> list[TenantKeyDTO]:
        rows = await self._session.scalars(
            select(TenantKey)
            .where(TenantKey.tenant_id == tenant_id)
            .order_by(TenantKey.purpose, TenantKey.version)
        )
        return [_to_dto(r) for r in rows]

    async def retire_active(self, tenant_id: uuid.UUID, purpose: str) -> int | None:
        """The version that was active, or None when someone else just retired it."""
        return await self._session.scalar(
            update(TenantKey)
            .where(
                TenantKey.tenant_id == tenant_id,
                TenantKey.purpose == purpose,
                TenantKey.state == "active",
            )
            .values(state="retired", retired_at=utcnow())
            .returning(TenantKey.version)
        )

    async def add_active(
        self, tenant_id: uuid.UUID, purpose: str, version: int, wrapped: WrappedKey
    ) -> None:
        self._session.add(
            TenantKey(
                tenant_id=tenant_id,
                purpose=purpose,
                version=version,
                state="active",
                kek_id=wrapped.key_id,
                wrapped_key=wrapped.blob,
                wrap_nonce=wrapped.nonce,
            )
        )
        await self._session.flush()

    async def lock_not_under(self, kek_id: str) -> list[TenantKeyDTO]:
        """Every company's keys still wrapped by another master key."""
        rows = await self._session.scalars(
            select(TenantKey)
            .where(TenantKey.kek_id != kek_id, TenantKey.wrapped_key.is_not(None))
            .order_by(TenantKey.id)
            .with_for_update(skip_locked=True)
        )
        return [_to_dto(r) for r in rows]

    async def set_wrap(self, key_id: uuid.UUID, wrapped: WrappedKey) -> None:
        await self._session.execute(
            update(TenantKey)
            .where(TenantKey.id == key_id)
            .values(kek_id=wrapped.key_id, wrapped_key=wrapped.blob, wrap_nonce=wrapped.nonce)
        )


class ParentKeyRepository:
    """The same reads for a company whose keys are not in its own database: each opens a
    session on the main database (unwrapped keys are cached, so these are few)."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get_active(self, tenant_id: uuid.UUID, purpose: str) -> TenantKeyDTO | None:
        async with self._sessions() as session:
            return await TenantKeyRepository(session).get_active(tenant_id, purpose)

    async def get_version(
        self, tenant_id: uuid.UUID, purpose: str, version: int
    ) -> TenantKeyDTO | None:
        async with self._sessions() as session:
            return await TenantKeyRepository(session).get_version(tenant_id, purpose, version)
