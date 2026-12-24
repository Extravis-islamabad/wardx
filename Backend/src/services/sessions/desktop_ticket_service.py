"""Opening a remote desktop or a web site from the browser: who may, and the ticket that proves it.

The API issues a ticket to a signed-in person; the gateway takes it when the browser
connects. It names the company, works once, for seconds, and only from the address it was
given to. The gateway then applies the full session rules (src/gateway/broker.py): a ticket
is not a grant.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Awaitable, Callable, Mapping, Sequence

from src.core.client_ip import in_networks, parse_networks
from src.core.context import Actor
from src.core.enums import Protocol, SafePermission, SecretType
from src.core.tenant import current_tenant
from src.errors.exceptions import ConflictError
from src.repositories.sessions.desktop_ticket_repository import DesktopTicketRepository
from src.services.inventory.account_service import AccountService
from src.services.inventory.target_service import TargetService

TICKET_SECONDS = 30
# Time to save the file, open it and answer the client's own questions.
CLIENT_TICKET_SECONDS = 120
_SEPARATOR = "."
_OPENED = {Protocol.RDP: "Remote desktop", Protocol.HTTPS: "Opening web sites"}

_KINDS = {1: "remote desktop", 2: "remote desktop or web site"}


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
        available: frozenset[str],
        transfers_of: Callable[[uuid.UUID], Awaitable[frozenset[str]]],
        trusted_proxies: Sequence[str] = (),
    ) -> None:
        self._tickets = tickets
        self._accounts = accounts
        self._targets = targets
        self._actor_for = actor_for
        self._available = available
        self._transfers_of = transfers_of
        self._proxies = parse_networks(trusted_proxies)

    async def issue(
        self,
        actor: Actor,
        account_id: uuid.UUID,
        *,
        opened: Mapping[str, str] = _OPENED,
        seconds: int = TICKET_SECONDS,
    ) -> tuple[str, frozenset[str]]:
        """The ticket, and what may cross the desktop it opens."""
        account = await self._accounts.get(account_id)
        await self._accounts.authorise(actor, account, SafePermission.USE, SafePermission.RETRIEVE)
        target = await self._targets.get(account.target_id)
        if target.protocol not in opened:
            raise ConflictError(f"{target.name} is not a {_KINDS[len(opened)]}")
        if target.protocol not in self._available:
            raise ConflictError(f"{_OPENED[target.protocol]} is not set up on this server")
        if account.secret_type != SecretType.PASSWORD:
            raise ConflictError("This needs a credential with a password")
        ticket = f"{current_tenant().tenant_id}{_SEPARATOR}{secrets.token_urlsafe(32)}"
        await self._tickets.add(
            _hash(ticket),
            user_id=actor.id,
            account_id=account_id,
            source_ip=actor.source_ip,
            seconds=seconds,
        )
        await self._tickets.commit()
        if target.protocol != Protocol.RDP:
            return ticket, frozenset()
        return ticket, await self._transfers_of(account.safe_id)

    async def issue_for_client(self, actor: Actor, account_id: uuid.UUID) -> str:
        """A ticket for the person's own RDP client: its user name (src/gateway/rdp)."""
        ticket, _ = await self.issue(
            actor,
            account_id,
            opened={Protocol.RDP: _OPENED[Protocol.RDP]},
            seconds=CLIENT_TICKET_SECONDS,
        )
        return ticket

    def _same_place(self, given_to: str | None, used_from: str | None) -> bool:
        """The same address; or both hidden behind our own proxies or Docker's, where the web
        server and the RDP port see different ones for the same person."""
        return given_to == used_from or (
            in_networks(given_to, self._proxies) and in_networks(used_from, self._proxies)
        )

    async def take(self, ticket: str, source_ip: str | None) -> tuple[Actor, uuid.UUID] | None:
        """Who the ticket was given to and for which account; None if it is not good."""
        taken = await self._tickets.take(_hash(ticket))
        await self._tickets.commit()
        if taken is None or not self._same_place(taken[2], source_ip):
            return None
        actor = await self._actor_for(taken[0], source_ip)
        return (actor, taken[1]) if actor else None
