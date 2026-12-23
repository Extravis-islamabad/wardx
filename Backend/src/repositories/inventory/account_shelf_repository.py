"""Starred and opened accounts, per person (inventory.account_stars, account_opens)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from src.models import AccountOpen, AccountStar, utcnow
from src.repositories.base import BaseRepository


class AccountShelfRepository(BaseRepository):
    async def starred(self, user_id: uuid.UUID, account_ids: Sequence[uuid.UUID]) -> set[uuid.UUID]:
        """Which of ``account_ids`` this person starred."""
        if not account_ids:
            return set()
        return set(
            await self._session.scalars(
                select(AccountStar.account_id).where(
                    AccountStar.user_id == user_id, AccountStar.account_id.in_(account_ids)
                )
            )
        )

    async def star(self, user_id: uuid.UUID, account_id: uuid.UUID) -> None:
        await self._session.execute(
            insert(AccountStar)
            .values(user_id=user_id, account_id=account_id, created_at=utcnow())
            .on_conflict_do_nothing()
        )

    async def unstar(self, user_id: uuid.UUID, account_id: uuid.UUID) -> None:
        await self._session.execute(
            delete(AccountStar).where(
                AccountStar.user_id == user_id, AccountStar.account_id == account_id
            )
        )

    async def record_open(self, user_id: uuid.UUID, account_id: uuid.UUID) -> None:
        now = utcnow()
        await self._session.execute(
            insert(AccountOpen)
            .values(user_id=user_id, account_id=account_id, open_count=1, last_opened_at=now)
            .on_conflict_do_update(
                index_elements=[AccountOpen.user_id, AccountOpen.account_id],
                set_={"open_count": AccountOpen.open_count + 1, "last_opened_at": now},
            )
        )
