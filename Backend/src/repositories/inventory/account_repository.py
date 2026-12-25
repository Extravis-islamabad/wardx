"""Privileged accounts (inventory.accounts), each loaded with its target."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.dashboard.stats_dto import AccountStatsDTO
from src.contracts.dto.inventory.account_dto import (
    AccountDTO,
    AccountFilterDTO,
    SafeBriefDTO,
    TargetBriefDTO,
)
from src.contracts.dto.rotation.rotation_dto import (
    CONFIRMED_UNTRUSTWORTHY,
    OUT_OF_SYNC,
    VERIFY_UNTRUSTWORTHY,
)
from src.contracts.dto.vault.extra_lock_dto import AccountLockDTO
from src.core.enums import AccountShelf, CheckoutStatus
from src.errors.exceptions import ConflictError
from src.models import Account, AccountFile, AccountOpen, AccountStar, Checkout, Safe, Target
from src.repositories.base import BaseRepository
from src.repositories.inventory.template_repository import template_dto
from src.repositories.safes.folder_repository import subtree_ids

# How many accounts "recent" and "most opened" show.
SHELF_SIZE = 15


def _to_dto(row: Account, active_checkouts: int = 0) -> AccountDTO:
    t, lock = row.target, row.extra_lock
    return AccountDTO(
        id=row.id,
        target=TargetBriefDTO(
            id=t.id,
            name=t.name,
            address=t.address,
            platform=t.platform,
            protocol=t.protocol,
            port=t.port,
            personal=t.owner_id is not None,
        ),
        safe=SafeBriefDTO(id=row.safe.id, name=row.safe.name),
        username=row.username,
        secret_type=row.secret_type,
        description=row.description,
        secret_version=row.secret_version,
        secret_updated_at=row.secret_updated_at,
        # The retired per-account flag is no longer read: approval is the safe's policy.
        requires_approval=row.safe.approval_required,
        exclusive_checkout=row.exclusive_checkout,
        max_checkout_minutes=row.max_checkout_minutes,
        rotation_interval_days=row.rotation_interval_days,
        password_length=row.password_length,
        last_rotated_at=row.last_rotated_at,
        last_rotation_status=row.last_rotation_status,
        created_at=row.created_at,
        active_checkouts=active_checkouts,
        rotate_after_use=row.rotate_after_use,
        reconcile_account_id=row.reconcile_account_id,
        sync_status=row.sync_status,
        last_verified_at=row.last_verified_at,
        last_verify_method=row.last_verify_method,
        rotation_status=row.rotation_status,
        risk_flags=tuple(row.risk_flags or ()),
        template=template_dto(row.template) if row.template else None,
        field_values=row.field_values,
        secret_fields=tuple(row.secret_fields),
        fields_version=row.fields_version,
        extra_lock=AccountLockDTO(lock.id, lock.name, lock.public_key) if lock else None,
    )


def _shelf(shelf: str, viewer_id: uuid.UUID | None):
    """(condition, leading order) that cuts the list to one of the viewer's shelves."""
    if shelf == AccountShelf.STARRED:
        starred = select(AccountStar.account_id).where(AccountStar.user_id == viewer_id)
        return Account.id.in_(starred), []
    if shelf == AccountShelf.HELD:
        held = select(Checkout.account_id).where(
            Checkout.user_id == viewer_id, Checkout.status == CheckoutStatus.ACTIVE
        )
        return Account.id.in_(held), []
    rank = AccountOpen.last_opened_at if shelf == AccountShelf.RECENT else AccountOpen.open_count
    mine = AccountOpen.user_id == viewer_id
    top = (
        select(AccountOpen.account_id)
        .where(mine)
        .order_by(rank.desc(), AccountOpen.account_id)
        .limit(SHELF_SIZE)
    )
    ranked = select(rank).where(mine, AccountOpen.account_id == Account.id).scalar_subquery()
    return Account.id.in_(top), [ranked.desc()]


class AccountRepository(BaseRepository):
    async def active_checkout_counts(
        self, account_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, int]:
        if not account_ids:
            return {}
        rows = await self._session.execute(
            select(Checkout.account_id, func.count())
            .where(Checkout.account_id.in_(account_ids), Checkout.status == CheckoutStatus.ACTIVE)
            .group_by(Checkout.account_id)
        )
        return dict(rows.all())

    async def list(
        self, filters: AccountFilterDTO, *, page: int, page_size: int
    ) -> tuple[list[AccountDTO], int]:
        conditions = []
        if filters.target_id:
            conditions.append(Account.target_id == filters.target_id)
        if filters.safe_id:
            conditions.append(
                Account.safe_id.in_(select(subtree_ids(filters.safe_id).c.id))
                if filters.include_subfolders
                else Account.safe_id == filters.safe_id
            )
        if filters.safe_ids is not None:
            conditions.append(Account.safe_id.in_(filters.safe_ids))
        if filters.search:
            like = f"%{filters.search.lower()}%"
            conditions.append(
                or_(
                    func.lower(Account.username).like(like),
                    func.lower(Target.name).like(like),
                    func.lower(Target.address).like(like),
                )
            )
        order = []
        if filters.shelf:
            condition, order = _shelf(filters.shelf, filters.viewer_id)
            conditions.append(condition)
        base = select(Account).join(Account.target).where(*conditions)
        total = await self._session.scalar(select(func.count()).select_from(base.subquery()))
        rows = list(
            await self._session.scalars(
                base.order_by(*order, func.lower(Target.name), func.lower(Account.username))
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        )
        counts = await self.active_checkout_counts([a.id for a in rows])
        return [_to_dto(a, counts.get(a.id, 0)) for a in rows], total or 0

    async def stats(self, safe_ids: frozenset[uuid.UUID] | None) -> AccountStatsDTO:
        """KPI counts over the accounts in ``safe_ids`` (None: every account), one query."""
        scope = [] if safe_ids is None else [Account.safe_id.in_(safe_ids)]
        in_use = Account.id.in_(
            select(Checkout.account_id).where(Checkout.status == CheckoutStatus.ACTIVE)
        )
        unsynced = (OUT_OF_SYNC, VERIFY_UNTRUSTWORTHY, CONFIRMED_UNTRUSTWORTHY)
        row = (
            await self._session.execute(
                select(
                    func.count(),
                    func.count().filter(in_use),
                    # Approval is the safe's policy, as in _to_dto.
                    func.count().filter(Safe.approval_required),
                    func.count().filter(Account.exclusive_checkout),
                    func.count().filter(Account.secret_version == 0),
                    func.count().filter(Account.sync_status.in_(unsynced)),
                    func.count().filter(func.cardinality(Account.risk_flags) > 0),
                )
                .select_from(Account)
                .join(Safe, Safe.id == Account.safe_id)
                .where(*scope)
            )
        ).one()
        return AccountStatsDTO(*row)

    async def get(self, account_id: uuid.UUID, *, lock: bool = False) -> AccountDTO | None:
        """The account with its active check-out count; ``lock`` holds the account row
        until the transaction ends, which serialises check-outs and secret writes."""
        # populate_existing: a just-created account in the identity map gets its target loaded.
        stmt = (
            select(Account)
            .where(Account.id == account_id)
            .execution_options(populate_existing=True)
        )
        if lock:
            # Lock only the account row, not the joined target.
            stmt = stmt.with_for_update(of=Account)
        row = (await self._session.execute(stmt)).scalar_one_or_none()
        if row is None:
            return None
        counts = await self.active_checkout_counts([row.id])
        return _to_dto(row, counts.get(row.id, 0))

    async def safe_ids_for(self, account_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, uuid.UUID]:
        """account id -> its safe id (for audit attribution in bulk jobs)."""
        if not account_ids:
            return {}
        rows = await self._session.execute(
            select(Account.id, Account.safe_id).where(Account.id.in_(list(account_ids)))
        )
        return dict(rows.all())

    async def list_for_target(self, target_id: uuid.UUID) -> list[AccountDTO]:
        """Every account on a target (without active check-out counts)."""
        rows = await self._session.scalars(select(Account).where(Account.target_id == target_id))
        return [_to_dto(a) for a in rows]

    async def ids_for_target(self, target_id: uuid.UUID) -> list[uuid.UUID]:
        return list(
            await self._session.scalars(select(Account.id).where(Account.target_id == target_id))
        )

    async def create(self, values: dict[str, Any]) -> uuid.UUID:
        row = Account(**values)
        self._session.add(row)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            raise ConflictError("This account already exists on the target") from exc
        return row.id

    async def update(self, account_id: uuid.UUID, changes: dict[str, Any]) -> None:
        row = await self._session.get(Account, account_id)
        for field, value in changes.items():
            setattr(row, field, value)
        await self._session.flush()

    async def file_ids(self, account_ids: Sequence[uuid.UUID]) -> list[uuid.UUID]:
        """The files kept with these accounts."""
        return list(
            await self._session.scalars(
                select(AccountFile.id).where(AccountFile.account_id.in_(account_ids))
            )
        )

    async def delete(self, account_id: uuid.UUID) -> None:
        row = await self._session.get(Account, account_id)
        if row is not None:
            await self._session.delete(row)
            await self._session.flush()
