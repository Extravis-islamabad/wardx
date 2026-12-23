"""A person's own shelf over the accounts they can list: stars and recently opened.

These are personal view preferences, not access: they grant nothing, hold no secret, and
are not audited (revealing or connecting is, as always).
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from src.core.context import Actor
from src.repositories.inventory.account_shelf_repository import AccountShelfRepository
from src.services.inventory.account_service import AccountService


class AccountShelfService:
    def __init__(self, shelf: AccountShelfRepository, accounts: AccountService) -> None:
        self._shelf = shelf
        self._accounts = accounts

    async def starred(self, actor: Actor, account_ids: Sequence[uuid.UUID]) -> set[uuid.UUID]:
        return await self._shelf.starred(actor.id, account_ids)

    async def set_star(self, actor: Actor, account_id: uuid.UUID, starred: bool) -> None:
        await self._accounts.get_visible(actor, account_id)
        if starred:
            await self._shelf.star(actor.id, account_id)
        else:
            await self._shelf.unstar(actor.id, account_id)
        await self._shelf.commit()

    async def record_open(self, actor: Actor, account_id: uuid.UUID) -> None:
        await self._accounts.get_visible(actor, account_id)
        await self._shelf.record_open(actor.id, account_id)
        await self._shelf.commit()
