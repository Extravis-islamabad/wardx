"""Opening a remote desktop from the browser: who may, and the ticket that proves it.

The API issues a ticket to a signed-in person; the gateway takes it when the browser
connects. It names the company, works once, for seconds, and only from the address it was
given to. The gateway then applies the full session rules (src/gateway/broker.py): a ticket
is not a grant.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Awaitable, Callable

from src.core.context import Actor
from src.core.enums import Protocol, SafePermission, SecretType
from src.core.tenant import current_tenant
from src.errors.exceptions import ConflictError
from src.repositories.sessions.desktop_ticket_repository import DesktopTicketRepository
from src.services.inventory.account_service import AccountService
from src.services.inventory.target_service import TargetService

TICKET_SECONDS = 30
_SEPARATOR = "."


def ticket_tenant(ticket: str) -> uuid.UUID | None:
    """The company a ticket belongs to, so the gateway knows which database to ask."""
    try:
        return uuid.UUID(ticket.partition(_SEPARATOR)[0])
    except ValueError:
        return None


def _hash(ticket: str) -> str:
    return hashlib.sha256(ticket.encode()).hexdigest()


class DesktopTicketService:
    def __init__(
        self,
        tickets: DesktopTicketRepository,
        accounts: AccountService,
        targets: TargetService,
        actor_for: Callable[[uuid.UUID, str | None], Awaitable[Actor | None]],
        available: bool,
    ) -> None:
        self._tickets = tickets
        self._accounts = accounts
        self._targets = targets
        self._actor_for = actor_for
        self._available = available

    async def issue(self, actor: Actor, account_id: uuid.UUID) -> str:
        if not self._available:
            raise ConflictError("Remote desktop is not set up on this server")
        account = await self._accounts.get(account_id)
        await self._accounts.authorise(actor, account, SafePermission.USE, SafePermission.RETRIEVE)
        target = await self._targets.get(account.target_id)
        if target.protocol != Protocol.RDP:
            raise ConflictError(f"{target.name} is not a remote desktop target")
        if account.secret_type != SecretType.PASSWORD:
            raise ConflictError("Remote desktop needs an account with a password")
        ticket = f"{current_tenant().tenant_id}{_SEPARATOR}{secrets.token_urlsafe(32)}"
        await self._tickets.add(
            _hash(ticket),
            user_id=actor.id,
            account_id=account_id,
            source_ip=actor.source_ip,
            seconds=TICKET_SECONDS,
        )
        await self._tickets.commit()
        return ticket

    async def take(self, ticket: str, source_ip: str | None) -> tuple[Actor, uuid.UUID] | None:
        """Who the ticket was given to and for which account; None if it is not good."""
        taken = await self._tickets.take(_hash(ticket))
        await self._tickets.commit()
        if taken is None or taken[2] != source_ip:
            return None
        actor = await self._actor_for(taken[0], source_ip)
        return (actor, taken[1]) if actor else None
