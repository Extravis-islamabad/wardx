"""Apps a person connected to PAMX (iam.connected_apps)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import delete, select, update

from src.contracts.dto.identity.connected_app_dto import ConnectedAppDTO
from src.models import ConnectedApp, utcnow
from src.repositories.base import BaseRepository

_FIELDS = tuple(ConnectedAppDTO.__dataclass_fields__)


def _dto(row: ConnectedApp | None) -> ConnectedAppDTO | None:
    return ConnectedAppDTO(**{f: getattr(row, f) for f in _FIELDS}) if row else None


class ConnectedAppRepository(BaseRepository):
    async def add(self, values: dict[str, Any]) -> uuid.UUID:
        # What nobody collected in time goes away.
        await self._session.execute(
            delete(ConnectedApp).where(ConnectedApp.code_expires_at < utcnow())
        )
        row = ConnectedApp(**values)
        self._session.add(row)
        await self._session.flush()
        return row.id

    async def collect(self, code_hash: str) -> ConnectedAppDTO | None:
        """The app a code stands for. Once: whoever comes second gets nothing."""
        row = await self._session.scalar(
            update(ConnectedApp)
            .where(ConnectedApp.code_hash == code_hash, ConnectedApp.code_expires_at > utcnow())
            .values(code_hash=None, code_expires_at=None, last_used_at=utcnow())
            .returning(ConnectedApp)
        )
        return _dto(row)

    async def live(self, app_id: uuid.UUID) -> ConnectedAppDTO | None:
        return _dto(
            await self._session.scalar(
                select(ConnectedApp).where(
                    ConnectedApp.id == app_id,
                    ConnectedApp.ended_at.is_(None),
                    ConnectedApp.code_hash.is_(None),
                )
            )
        )

    async def of_user(self, user_id: uuid.UUID, token_version: int) -> list[ConnectedAppDTO]:
        rows = await self._session.scalars(
            select(ConnectedApp)
            .where(
                ConnectedApp.user_id == user_id,
                ConnectedApp.token_version == token_version,
                ConnectedApp.ended_at.is_(None),
                ConnectedApp.code_hash.is_(None),
            )
            .order_by(ConnectedApp.created_at)
        )
        return [_dto(r) for r in rows]

    async def used(self, app_id: uuid.UUID, source_ip: str | None) -> None:
        await self._session.execute(
            update(ConnectedApp)
            .where(ConnectedApp.id == app_id)
            .values(last_used_at=utcnow(), last_ip=source_ip)
        )

    async def carry_along(self, user_id: uuid.UUID, old: int, new: int) -> None:
        """The person signed out of the console: their apps stay connected."""
        await self._session.execute(
            update(ConnectedApp)
            .where(ConnectedApp.user_id == user_id, ConnectedApp.token_version == old)
            .values(token_version=new)
        )

    async def end(self, app_id: uuid.UUID) -> None:
        await self._session.execute(
            update(ConnectedApp)
            .where(ConnectedApp.id == app_id)
            .values(ended_at=utcnow(), code_hash=None)
        )
