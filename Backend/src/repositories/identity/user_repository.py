"""Users (iam.users)."""

from __future__ import annotations

import builtins
import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.dashboard.stats_dto import UserStatsDTO
from src.contracts.dto.identity.user_dto import UserDTO, UserFilterDTO
from src.core.enums import Role
from src.core.permissions import role_permissions
from src.errors.exceptions import ConflictError
from src.models import CustomRole, User, UserMfa
from src.repositories.base import BaseRepository


def _to_dto(row: User, custom: CustomRole | None = None) -> UserDTO:
    return UserDTO(
        id=row.id,
        username=row.username,
        email=row.email,
        full_name=row.full_name,
        password_hash=row.password_hash,
        role=row.role,
        is_active=row.is_active,
        token_version=row.token_version,
        failed_logins=row.failed_logins,
        locked_until=row.locked_until,
        last_login_at=row.last_login_at,
        auth_source=row.auth_source,
        external_id=row.external_id,
        directory_synced_at=row.directory_synced_at,
        disabled_reason=row.disabled_reason,
        created_at=row.created_at,
        role_permissions=(frozenset(custom.permissions) if custom else role_permissions(row.role)),
        custom_role_id=custom.id if custom else None,
        custom_role_name=custom.name if custom else None,
        role_requires_mfa=bool(custom and custom.requires_mfa),
    )


class UserRepository(BaseRepository):
    async def _dtos(self, rows: Iterable[User]) -> builtins.list[UserDTO]:
        """DTOs with each person's custom role, read in one query when anyone has one."""
        rows = [*rows]
        ids = {u.custom_role_id for u in rows if u.custom_role_id}
        roles = {}
        if ids:
            found = await self._session.scalars(select(CustomRole).where(CustomRole.id.in_(ids)))
            roles = {r.id: r for r in found}
        # A missing role must fail loudly, never fall back to a wider bundle.
        return [_to_dto(u, roles[u.custom_role_id] if u.custom_role_id else None) for u in rows]

    async def _dto(self, row: User) -> UserDTO:
        return (await self._dtos([row]))[0]

    async def list(
        self, filters: UserFilterDTO, *, page: int, page_size: int
    ) -> tuple[list[UserDTO], int]:
        conditions = []
        if filters.search:
            like = f"%{filters.search.lower()}%"
            conditions.append(
                func.lower(User.username).like(like)
                | func.lower(func.coalesce(User.full_name, "")).like(like)
            )
        total = (
            await self._session.execute(select(func.count()).select_from(User).where(*conditions))
        ).scalar_one()
        rows = await self._session.scalars(
            select(User)
            .where(*conditions)
            .order_by(func.lower(User.username))
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return await self._dtos(rows), total

    async def stats(self) -> UserStatsDTO:
        """KPI counts over every user, one query."""
        mfa = exists().where(UserMfa.user_id == User.id, UserMfa.enabled)
        active = User.is_active
        admin = User.role == Role.ADMIN
        total, n_active, admins, approvers, directory, mfa_on, admins_no_mfa, locked = (
            await self._session.execute(
                select(
                    func.count(),
                    func.count().filter(active),
                    func.count().filter(active, admin),
                    func.count().filter(active, User.role == Role.APPROVER),
                    func.count().filter(User.auth_source == "ldap"),
                    func.count().filter(mfa),
                    func.count().filter(active, admin, ~mfa),
                    func.count().filter(User.locked_until > func.now()),
                ).select_from(User)
            )
        ).one()
        return UserStatsDTO(
            total=total,
            active=n_active,
            disabled=total - n_active,
            admins=admins,
            approvers=approvers,
            directory=directory,
            mfa_enabled=mfa_on,
            admins_without_mfa=admins_no_mfa,
            locked=locked,
        )

    async def get(self, user_id: uuid.UUID, *, lock: bool = False) -> UserDTO | None:
        """The user; ``lock`` holds the row until the transaction ends."""
        row = await self._session.get(User, user_id, with_for_update=lock or None)
        return await self._dto(row) if row else None

    async def find_by_username(self, username: str, *, lock: bool = False) -> UserDTO | None:
        """The user with this login name, ignoring case."""
        stmt = select(User).where(func.lower(User.username) == username.lower())
        if lock:
            stmt = stmt.with_for_update()
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        return await self._dto(row) if row else None

    async def directory_users(self) -> list[UserDTO]:
        """Every directory (auth_source 'ldap') user, by username. No row locks."""
        rows = await self._session.scalars(
            select(User).where(User.auth_source == "ldap").order_by(User.username)
        )
        return await self._dtos(rows)

    async def active(self) -> builtins.list[UserDTO]:
        return await self._dtos(await self._session.scalars(select(User).where(User.is_active)))

    async def count(self) -> int:
        return (await self._session.execute(select(func.count()).select_from(User))).scalar_one()

    async def count_active_admins(self) -> int:
        return (
            await self._session.execute(
                select(func.count())
                .select_from(User)
                .where(User.role == Role.ADMIN, User.is_active)
            )
        ).scalar_one()

    async def create(self, values: dict[str, Any]) -> UserDTO:
        row = User(**values)
        self._session.add(row)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            raise ConflictError("Username already exists") from exc
        return await self._dto(row)

    async def update(self, user_id: uuid.UUID, changes: dict[str, Any]) -> UserDTO:
        row = await self._session.get(User, user_id)
        for field, value in changes.items():
            setattr(row, field, value)
        await self._session.flush()
        return await self._dto(row)
