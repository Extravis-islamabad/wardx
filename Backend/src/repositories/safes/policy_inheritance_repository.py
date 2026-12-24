"""Copying a folder's policies to the folders that inherit them."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, insert, select, update

from src.models import Safe, SafeApprovalLevel
from src.repositories.base import BaseRepository

# Everything a folder decides about its accounts, except who its members are.
POLICY_COLUMNS = (
    # approval (the levels are rows of their own)
    "approval_required",
    "ticket_mode",
    "ticket_pattern",
    "ticket_system_id",
    "approval_window_minutes",
    "approval_multi_use",
    "level_timeout_hours",
    # rotation
    "rotate_after_use",
    "rotation_interval_days",
    "verify_interval_hours",
    "auto_reconcile",
    "maintenance_window",
    "max_release_wait_minutes",
    # application access
    "allow_app_fetch",
    "app_cache_seconds",
    # remote desktops
    "desktop_transfers",
    "desktop_keys",
)
_LEVEL_COLUMNS = ("position", "required_approvals", "approver_type", "approver_key")


class PolicyInheritanceRepository(BaseRepository):
    async def inherits(self, folder_id: uuid.UUID) -> bool:
        return bool(
            await self._session.scalar(select(Safe.inherit_policy).where(Safe.id == folder_id))
        )

    async def set_inherits(self, folder_id: uuid.UUID, inherits: bool) -> None:
        await self._session.execute(
            update(Safe).where(Safe.id == folder_id).values(inherit_policy=inherits)
        )

    async def followers(self, folder_id: uuid.UUID) -> list[uuid.UUID]:
        """The folders below that take their policies from this one, at any depth. A folder
        with its own policies stops the search: those under it follow that one."""
        tree = (
            select(Safe.id)
            .where(Safe.parent_id == folder_id, Safe.inherit_policy)
            .cte(recursive=True)
        )
        tree = tree.union_all(
            select(Safe.id).where(Safe.parent_id == tree.c.id, Safe.inherit_policy)
        )
        return list(await self._session.scalars(select(tree.c.id)))

    async def copy(self, source_id: uuid.UUID, folder_ids: list[uuid.UUID]) -> None:
        if not folder_ids:
            return
        row = (
            await self._session.execute(
                select(*(getattr(Safe, c) for c in POLICY_COLUMNS)).where(Safe.id == source_id)
            )
        ).one()
        await self._session.execute(
            update(Safe).where(Safe.id.in_(folder_ids)).values(**row._asdict())
        )
        await self._session.execute(
            delete(SafeApprovalLevel).where(SafeApprovalLevel.safe_id.in_(folder_ids))
        )
        levels = (
            await self._session.execute(
                select(*(getattr(SafeApprovalLevel, c) for c in _LEVEL_COLUMNS)).where(
                    SafeApprovalLevel.safe_id == source_id
                )
            )
        ).all()
        copies = [{"safe_id": f, **level._asdict()} for f in folder_ids for level in levels]
        if copies:
            await self._session.execute(insert(SafeApprovalLevel), copies)
