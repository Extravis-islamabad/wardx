"""Password changers administrators wrote (inventory.password_changers)."""

from __future__ import annotations

import builtins
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.rotation.changer_dto import ChangerScript, PasswordChangerDTO
from src.errors.exceptions import ConflictError
from src.models import PasswordChanger, Target
from src.repositories.base import BaseRepository


def _to_dto(row: PasswordChanger, target_count: int = 0) -> PasswordChangerDTO:
    return PasswordChangerDTO(
        id=row.id,
        name=row.name,
        description=row.description,
        script=ChangerScript.load(row.script),
        target_count=target_count,
    )


class ChangerRepository(BaseRepository):
    async def list(self) -> builtins.list[PasswordChangerDTO]:
        used = (
            select(Target.changer_id, func.count().label("n"))
            .where(Target.changer_id.is_not(None))
            .group_by(Target.changer_id)
            .subquery()
        )
        rows = await self._session.execute(
            select(PasswordChanger, func.coalesce(used.c.n, 0))
            .outerjoin(used, used.c.changer_id == PasswordChanger.id)
            .order_by(func.lower(PasswordChanger.name))
        )
        return [_to_dto(row, n) for row, n in rows.all()]

    async def exists(self, changer_id: uuid.UUID) -> bool:
        return await self._session.get(PasswordChanger, changer_id) is not None

    async def get(self, changer_id: uuid.UUID, *, lock: bool = False) -> PasswordChangerDTO | None:
        stmt = (
            select(PasswordChanger)
            .where(PasswordChanger.id == changer_id)
            .execution_options(populate_existing=True)
        )
        row = await self._session.scalar(stmt.with_for_update() if lock else stmt)
        if row is None:
            return None
        count = await self._session.scalar(
            select(func.count()).select_from(Target).where(Target.changer_id == changer_id)
        )
        return _to_dto(row, count or 0)

    async def create(self, values: dict[str, Any]) -> PasswordChangerDTO:
        row = PasswordChanger(**values)
        self._session.add(row)
        await self._flush()
        return _to_dto(row)

    async def update(self, changer_id: uuid.UUID, changes: dict[str, Any]) -> None:
        row = await self._session.get(PasswordChanger, changer_id)
        for field, value in changes.items():
            setattr(row, field, value)
        await self._flush()

    async def delete(self, changer_id: uuid.UUID) -> None:
        await self._session.delete(await self._session.get(PasswordChanger, changer_id))
        try:
            await self._session.flush()
        except IntegrityError as exc:  # a target was given it meanwhile
            raise ConflictError("Targets still use this password changer") from exc

    async def _flush(self) -> None:
        try:
            await self._session.flush()
        except IntegrityError as exc:
            raise ConflictError("A password changer with this name already exists") from exc
