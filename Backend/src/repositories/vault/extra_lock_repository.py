"""Extra locks (vault.extra_locks), their members and people's lock keys."""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.vault.extra_lock_dto import ExtraLockDTO, LockKeyDTO, LockPersonDTO
from src.errors.exceptions import ConflictError
from src.models import Account, ExtraLock, ExtraLockMember, LockKey, User
from src.repositories.base import BaseRepository


def _person(row: Any) -> LockPersonDTO:
    return LockPersonDTO(row.id, row.username, row.full_name)


class ExtraLockRepository(BaseRepository):
    # ── People's own keys ──

    async def key(self, user_id: uuid.UUID, *, lock: bool = False) -> LockKeyDTO | None:
        stmt = (
            select(LockKey)
            .where(LockKey.user_id == user_id)
            .execution_options(populate_existing=True)
        )
        row = await self._session.scalar(stmt.with_for_update() if lock else stmt)
        if row is None:
            return None
        return LockKeyDTO(
            row.user_id, row.public_key, row.secret_version, row.failed_attempts, row.locked_until
        )

    async def add_key(self, user_id: uuid.UUID, public_key: bytes, version: int) -> None:
        self._session.add(LockKey(user_id=user_id, public_key=public_key, secret_version=version))
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("You have a lock password already") from exc

    async def update_key(self, user_id: uuid.UUID, changes: dict[str, Any]) -> None:
        await self._session.execute(
            update(LockKey).where(LockKey.user_id == user_id).values(**changes)
        )

    async def delete_key(self, user_id: uuid.UUID) -> None:
        await self._session.execute(delete(LockKey).where(LockKey.user_id == user_id))

    async def people(self) -> list[LockPersonDTO]:
        """Everybody who can be given a lock."""
        rows = await self._session.execute(
            select(User.id, User.username, User.full_name)
            .join(LockKey, LockKey.user_id == User.id)
            .where(User.is_active)
            .order_by(User.username)
        )
        return [_person(r) for r in rows]

    # ── Locks ──

    async def list(self, lock_id: uuid.UUID | None = None) -> list[ExtraLockDTO]:
        only = [ExtraLock.id == lock_id] if lock_id else []
        used = (
            select(func.count())
            .select_from(Account)
            .where(Account.extra_lock_id == ExtraLock.id)
            .correlate(ExtraLock)
            .scalar_subquery()
        )
        locks = (
            await self._session.execute(
                select(
                    ExtraLock.id,
                    ExtraLock.name,
                    ExtraLock.description,
                    ExtraLock.created_at,
                    used.label("credentials"),
                )
                .where(*only)
                .order_by(ExtraLock.name)
            )
        ).all()
        members: dict[uuid.UUID, list[LockPersonDTO]] = defaultdict(list)
        for row in await self._session.execute(
            select(ExtraLockMember.lock_id, User.id, User.username, User.full_name)
            .join(User, User.id == ExtraLockMember.user_id)
            .order_by(User.username)
        ):
            members[row.lock_id].append(_person(row))
        return [
            ExtraLockDTO(
                r.id, r.name, r.description, r.created_at, r.credentials, tuple(members[r.id])
            )
            for r in locks
        ]

    async def public_key(self, lock_id: uuid.UUID) -> bytes | None:
        """Held, so that the lock is not deleted before what uses it is stored."""
        return await self._session.scalar(
            select(ExtraLock.public_key).where(ExtraLock.id == lock_id).with_for_update(read=True)
        )

    async def create(self, values: dict[str, Any]) -> None:
        self._session.add(ExtraLock(**values))
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("There is an extra lock with this name already") from exc

    async def delete(self, lock_id: uuid.UUID) -> None:
        await self._session.execute(delete(ExtraLock).where(ExtraLock.id == lock_id))

    async def hold(self, lock_id: uuid.UUID) -> None:
        """One change of the members at a time, so that the last one cannot get lost."""
        await self._session.execute(
            select(ExtraLock.id).where(ExtraLock.id == lock_id).with_for_update()
        )

    # ── Members ──

    async def sealed_key(self, lock_id: uuid.UUID, user_id: uuid.UUID) -> bytes | None:
        return await self._session.scalar(
            select(ExtraLockMember.sealed_key).where(
                ExtraLockMember.lock_id == lock_id, ExtraLockMember.user_id == user_id
            )
        )

    async def add_member(self, lock_id: uuid.UUID, user_id: uuid.UUID, sealed: bytes) -> None:
        self._session.add(ExtraLockMember(lock_id=lock_id, user_id=user_id, sealed_key=sealed))
        await self._session.flush()

    async def remove_member(self, lock_id: uuid.UUID, user_id: uuid.UUID) -> None:
        await self._session.execute(
            delete(ExtraLockMember).where(
                ExtraLockMember.lock_id == lock_id, ExtraLockMember.user_id == user_id
            )
        )

    # ── Credentials ──

    async def used_elsewhere(self, account_id: uuid.UUID) -> bool:
        """Whether PAMX itself signs in with it, to change another credential's password."""
        return bool(
            await self._session.scalar(
                select(func.count())
                .select_from(Account)
                .where(Account.reconcile_account_id == account_id)
            )
        )
