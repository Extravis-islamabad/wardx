"""Safes (inventory.safes), with their account and member counts."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.dashboard.stats_dto import SafeStatsDTO
from src.contracts.dto.safes.safe_dto import SafeDTO, SafeFilterDTO
from src.errors.exceptions import ConflictError
from src.models import Account, Safe, SafeMember
from src.repositories.base import BaseRepository

_DUPLICATE = "A safe with this name already exists here"


def _to_dto(row: Safe, accounts: int = 0, members: int = 0) -> SafeDTO:
    return SafeDTO(
        id=row.id,
        name=row.name,
        description=row.description,
        is_active=row.is_active,
        created_at=row.created_at,
        updated_at=row.updated_at,
        account_count=accounts,
        member_count=members,
        allow_app_fetch=row.allow_app_fetch,
        app_cache_seconds=row.app_cache_seconds,
        approval_required=row.approval_required,
        parent_id=row.parent_id,
        inherit_permissions=row.inherit_permissions,
        permission_source_id=row.permission_source_id,
        inherit_policy=row.inherit_policy,
        owner_id=row.owner_id,
        desktop_transfers=tuple(row.desktop_transfers),
        desktop_keys=row.desktop_keys,
    )


def _counts():
    accounts = (
        select(func.count())
        .select_from(Account)
        .where(Account.safe_id == Safe.id)
        .scalar_subquery()
    )
    members = (
        select(func.count())
        .select_from(SafeMember)
        .where(SafeMember.safe_id == Safe.permission_source_id)
        .scalar_subquery()
    )
    return accounts, members


class SafeRepository(BaseRepository):
    async def list(
        self, filters: SafeFilterDTO, *, page: int, page_size: int
    ) -> tuple[list[SafeDTO], int]:
        conditions = []
        if filters.ids is not None:
            conditions.append(Safe.id.in_(filters.ids))
        if filters.search:
            conditions.append(func.lower(Safe.name).like(f"%{filters.search.lower()}%"))
        total = await self._session.scalar(
            select(func.count()).select_from(Safe).where(*conditions)
        )
        accounts, members = _counts()
        rows = await self._session.execute(
            select(Safe, accounts, members)
            .where(*conditions)
            .order_by(func.lower(Safe.name))
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return [_to_dto(s, a, m) for s, a, m in rows.all()], total or 0

    async def stats(self, ids: frozenset[uuid.UUID] | None) -> SafeStatsDTO:
        """Counts over the safes in ``ids`` (None: every safe). Health is the service's."""
        scope = [] if ids is None else [Safe.id.in_(ids)]
        safes = select(Safe.id).where(*scope)
        total, app_fetch, approval = (
            await self._session.execute(
                select(
                    func.count(),
                    func.count().filter(Safe.allow_app_fetch),
                    func.count().filter(Safe.approval_required),
                )
                .select_from(Safe)
                .where(*scope)
            )
        ).one()
        accounts = await self._session.scalar(
            select(func.count()).select_from(Account).where(Account.safe_id.in_(safes))
        )
        members = await self._session.scalar(
            select(func.count())
            .select_from(SafeMember)
            .where(SafeMember.safe_id.in_(select(Safe.permission_source_id).where(*scope)))
        )
        return SafeStatsDTO(
            total=total,
            accounts=accounts or 0,
            memberships=members or 0,
            app_fetch_allowed=app_fetch,
            approval_required=approval,
        )

    async def get(self, safe_id: uuid.UUID, *, lock: bool = False) -> SafeDTO | None:
        accounts, members = _counts()
        stmt = (
            select(Safe, accounts, members)
            .where(Safe.id == safe_id)
            .execution_options(populate_existing=True)
        )
        if lock:
            stmt = stmt.with_for_update(of=Safe)
        row = (await self._session.execute(stmt)).one_or_none()
        return _to_dto(*row) if row else None

    async def owned_by(self, user_id: uuid.UUID) -> SafeDTO | None:
        """The person's own folder."""
        safe_id = await self._session.scalar(select(Safe.id).where(Safe.owner_id == user_id))
        return await self.get(safe_id) if safe_id else None

    async def free_name(self, parent_id: uuid.UUID | None, wanted: str) -> str:
        """``wanted``, or with a number when a folder there already has that name."""
        taken = set(
            await self._session.scalars(
                select(func.lower(Safe.name)).where(
                    Safe.parent_id == parent_id if parent_id else Safe.parent_id.is_(None)
                )
            )
        )
        wanted, n = wanted[:140], 2
        name = wanted
        while name.lower() in taken:
            name, n = f"{wanted} {n}", n + 1
        return name

    async def active_ids(self) -> set[uuid.UUID]:
        return set(await self._session.scalars(select(Safe.id).where(Safe.is_active)))

    async def create(self, values: dict[str, Any]) -> uuid.UUID:
        safe_id = values.get("id") or uuid.uuid4()
        row = Safe(**{"id": safe_id, "permission_source_id": safe_id, **values})
        self._session.add(row)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            raise ConflictError(_DUPLICATE) from exc
        return row.id

    async def update(self, safe_id: uuid.UUID, changes: dict[str, Any]) -> None:
        row = await self._session.get(Safe, safe_id)
        for key, value in changes.items():
            setattr(row, key, value)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            raise ConflictError(_DUPLICATE) from exc
