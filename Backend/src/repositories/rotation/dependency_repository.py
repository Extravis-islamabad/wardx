"""Dependencies of accounts (access.account_dependencies)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import case, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import aliased

from src.contracts.dto.rotation.dependency_dto import MAX_ATTEMPTS, DependencyDTO
from src.contracts.dto.rotation.rotation_dto import (
    CONFIRMED_UNTRUSTWORTHY,
    IN_SYNC,
    UNVERIFIED,
    VERIFY_UNTRUSTWORTHY,
)
from src.models import Account, AccountDependency, Target
from src.repositories.base import BaseRepository

# The stored password is known to be the account's: a login with it worked. After somebody
# stores another one by hand that is unknown until a verify succeeds.
_PROVEN = (IN_SYNC, UNVERIFIED, VERIFY_UNTRUSTWORTHY, CONFIRMED_UNTRUSTWORTHY)
_Via = aliased(Account)


def _rows():
    return (
        select(AccountDependency, Account.secret_version, Target.name, _Via.username)
        .join(Account, Account.id == AccountDependency.account_id)
        .join(Target, Target.id == AccountDependency.target_id)
        .outerjoin(_Via, _Via.id == AccountDependency.via_account_id)
        .execution_options(populate_existing=True)
    )


def _dto(row) -> DependencyDTO:
    d, version, target, via = row
    return DependencyDTO(
        id=d.id,
        account_id=d.account_id,
        target_id=d.target_id,
        target_name=target,
        via_account_id=d.via_account_id,
        via_username=via,
        kind=d.kind,
        name=d.name,
        restart=d.restart,
        applied_version=d.applied_version,
        tried_version=d.tried_version,
        attempts=d.attempts,
        needs_start=d.needs_start,
        detail=d.detail,
        updated_at=d.updated_at,
        secret_version=version,
    )


class DependencyRepository(BaseRepository):
    async def for_account(self, account_id: uuid.UUID) -> list[DependencyDTO]:
        rows = await self._session.execute(
            _rows()
            .where(AccountDependency.account_id == account_id)
            .order_by(func.lower(Target.name), AccountDependency.kind, AccountDependency.name)
        )
        return [_dto(r) for r in rows]

    async def add(self, values: list[dict[str, Any]]) -> list[tuple[str, str]]:
        """Register them; the (kind, name) of those not registered before."""
        added = await self._session.execute(
            insert(AccountDependency)
            .values(values)
            .on_conflict_do_nothing()
            .returning(AccountDependency.kind, AccountDependency.name)
        )
        return [(kind, name) for kind, name in added]

    async def update(self, dependency_id: uuid.UUID, changes: dict[str, Any]) -> None:
        row = await self._session.get(AccountDependency, dependency_id)
        for key, value in changes.items():
            setattr(row, key, value)
        await self._session.flush()

    async def delete(self, dependency_id: uuid.UUID) -> None:
        await self._session.execute(
            delete(AccountDependency).where(AccountDependency.id == dependency_id)
        )

    async def claim(self, now: datetime, *, skip: set[uuid.UUID]) -> DependencyDTO | None:
        """The next one that lacks its account's current, proven password. Its row stays
        locked until the caller's transaction ends."""
        tried = case(
            (AccountDependency.tried_version == Account.secret_version, AccountDependency.attempts),
            else_=0,
        )
        row = (
            await self._session.execute(
                _rows()
                .where(
                    AccountDependency.applied_version != Account.secret_version,
                    Account.secret_version > 0,
                    Account.rotation_status == "idle",
                    Account.sync_status.in_(_PROVEN),
                    tried < MAX_ATTEMPTS,
                    # A wait after a failure is for that password, not for a newer one.
                    (tried == 0) | (AccountDependency.not_before <= now),
                    AccountDependency.id.not_in(skip),
                )
                .order_by(AccountDependency.not_before)
                .limit(1)
                .with_for_update(skip_locked=True, of=AccountDependency)
            )
        ).first()
        return _dto(row) if row else None
