"""Custom roles (iam.roles)."""

from __future__ import annotations

import builtins
import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.identity.role_dto import CustomRoleDTO
from src.errors.exceptions import ConflictError
from src.models import CustomRole, DirectoryConfig, User
from src.repositories.base import BaseRepository


def _to_dto(row: CustomRole, user_count: int = 0) -> CustomRoleDTO:
    return CustomRoleDTO(
        id=row.id,
        name=row.name,
        description=row.description,
        permissions=frozenset(row.permissions),
        requires_mfa=row.requires_mfa,
        created_at=row.created_at,
        updated_at=row.updated_at,
        user_count=user_count,
    )


class RoleRepository(BaseRepository):
    async def list(self) -> builtins.list[CustomRoleDTO]:
        held = (
            select(User.custom_role_id, func.count().label("n"))
            .where(User.custom_role_id.is_not(None))
            .group_by(User.custom_role_id)
            .subquery()
        )
        rows = await self._session.execute(
            select(CustomRole, func.coalesce(held.c.n, 0))
            .outerjoin(held, held.c.custom_role_id == CustomRole.id)
            .order_by(func.lower(CustomRole.name))
        )
        return [_to_dto(role, n) for role, n in rows.all()]

    async def built_in_counts(self) -> dict[str, int]:
        """How many people hold each built-in role (not counting custom-role holders)."""
        rows = await self._session.execute(
            select(User.role, func.count()).where(User.custom_role_id.is_(None)).group_by(User.role)
        )
        return dict(rows.tuples().all())

    async def get(self, role_id: uuid.UUID, *, lock: bool = False) -> CustomRoleDTO | None:
        row = await self._session.get(CustomRole, role_id, with_for_update=lock or None)
        if row is None:
            return None
        count = await self._session.scalar(
            select(func.count()).select_from(User).where(User.custom_role_id == role_id)
        )
        return _to_dto(row, count or 0)

    async def mapped_in_directory(self, role_id: uuid.UUID) -> bool:
        """A directory group gives this role to its members."""
        mappings = await self._session.scalar(select(DirectoryConfig.role_mappings))
        return any(m.get("custom_role_id") == str(role_id) for m in mappings or [])

    async def create(self, values: dict[str, Any]) -> CustomRoleDTO:
        row = CustomRole(**values)
        self._session.add(row)
        await self._flush()
        return _to_dto(row)

    async def update(self, role_id: uuid.UUID, changes: dict[str, Any]) -> None:
        row = await self._session.get(CustomRole, role_id)
        for field, value in changes.items():
            setattr(row, field, value)
        await self._flush()

    async def delete(self, role_id: uuid.UUID) -> None:
        await self._session.delete(await self._session.get(CustomRole, role_id))
        try:
            await self._session.flush()
        except IntegrityError as exc:  # someone was given the role meanwhile
            raise ConflictError("People still hold this role") from exc

    async def _flush(self) -> None:
        try:
            await self._session.flush()
        except IntegrityError as exc:
            raise ConflictError("A role with this name already exists") from exc
