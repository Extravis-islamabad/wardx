"""The folder tree over inventory.safes: reading it, and moving a branch of it."""

from __future__ import annotations

import uuid
from collections.abc import Iterable

from sqlalchemy import delete, func, literal, select, text, update
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.safes.folder_dto import FolderDTO
from src.core.enums import PrincipalType
from src.errors.exceptions import ConflictError
from src.models import Account, Safe, SafeMember, utcnow
from src.repositories.base import BaseRepository

# Serialises moves: two at once could otherwise make a cycle neither sees.
_MOVE_LOCK = 0x5741_5244_0027


def _to_dto(row: Safe, accounts: int = 0) -> FolderDTO:
    return FolderDTO(
        id=row.id,
        name=row.name,
        parent_id=row.parent_id,
        inherit_permissions=row.inherit_permissions,
        permission_source_id=row.permission_source_id,
        is_active=row.is_active,
        account_count=accounts,
        inherit_policy=row.inherit_policy,
        owner_id=row.owner_id,
    )


def subtree_ids(root: uuid.UUID):
    """The folder and everything below it, as a selectable of (id, depth)."""
    tree = select(Safe.id, literal(0).label("depth")).where(Safe.id == root).cte(recursive=True)
    return tree.union_all(select(Safe.id, tree.c.depth + 1).where(Safe.parent_id == tree.c.id))


class FolderRepository(BaseRepository):
    async def tree(self, ids: frozenset[uuid.UUID] | None) -> list[FolderDTO]:
        """Every folder in ``ids`` (None: all of them), by name."""
        counts = (
            select(Account.safe_id, func.count().label("n")).group_by(Account.safe_id).subquery()
        )
        stmt = (
            select(Safe, func.coalesce(counts.c.n, 0))
            .outerjoin(counts, counts.c.safe_id == Safe.id)
            .order_by(func.lower(Safe.name))
        )
        if ids is not None:
            stmt = stmt.where(Safe.id.in_(ids))
        return [_to_dto(s, n) for s, n in (await self._session.execute(stmt)).all()]

    async def get(self, folder_id: uuid.UUID) -> FolderDTO | None:
        row = await self._session.get(Safe, folder_id, populate_existing=True)
        return _to_dto(row) if row else None

    async def lock_moves(self) -> None:
        await self._session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _MOVE_LOCK})

    async def lock_subtree(self, root: uuid.UUID) -> list[FolderDTO]:
        """The folder and its descendants, parents first, locked until the transaction ends
        (an account being added to one of them waits)."""
        depths = dict(
            (await self._session.execute(select(subtree_ids(root)))).all()  # (id, depth)
        )
        rows = await self._session.scalars(
            select(Safe)
            .where(Safe.id.in_(list(depths)))
            .order_by(Safe.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return [_to_dto(r) for r in sorted(rows, key=lambda r: depths[r.id])]

    async def has_accounts(self, folder_ids: Iterable[uuid.UUID]) -> bool:
        found = await self._session.scalar(
            select(Account.id).where(Account.safe_id.in_(list(folder_ids))).limit(1)
        )
        return found is not None

    async def has_group_members(self, folder_id: uuid.UUID) -> bool:
        found = await self._session.scalar(
            select(SafeMember.id)
            .where(
                SafeMember.safe_id == folder_id,
                SafeMember.principal_type == PrincipalType.GROUP,
            )
            .limit(1)
        )
        return found is not None

    async def set_location(
        self,
        folder_id: uuid.UUID,
        *,
        parent_id: uuid.UUID | None,
        inherit_permissions: bool,
        source_id: uuid.UUID,
    ) -> None:
        try:
            await self._session.execute(
                update(Safe)
                .where(Safe.id == folder_id)
                .values(
                    parent_id=parent_id,
                    inherit_permissions=inherit_permissions,
                    permission_source_id=source_id,
                    # The constraint holds a top-level folder to its own policies.
                    **({} if parent_id else {"inherit_policy": False}),
                    updated_at=utcnow(),
                )
            )
        except IntegrityError as exc:
            raise ConflictError("The destination already has a folder with this name") from exc

    async def set_source(self, folder_ids: list[uuid.UUID], source_id: uuid.UUID) -> None:
        if folder_ids:
            await self._session.execute(
                update(Safe).where(Safe.id.in_(folder_ids)).values(permission_source_id=source_id)
            )

    async def copy_members(
        self, source_id: uuid.UUID, folder_id: uuid.UUID, created_by: uuid.UUID | None
    ) -> None:
        rows = await self._session.scalars(
            select(SafeMember).where(SafeMember.safe_id == source_id)
        )
        self._session.add_all(
            [
                SafeMember(
                    safe_id=folder_id,
                    principal_type=m.principal_type,
                    principal_key=m.principal_key,
                    permissions=list(m.permissions or ()),
                    created_by=created_by,
                )
                for m in rows.all()
            ]
        )
        await self._session.flush()

    async def clear_members(self, folder_id: uuid.UUID) -> None:
        await self._session.execute(delete(SafeMember).where(SafeMember.safe_id == folder_id))
