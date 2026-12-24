"""One-time passwords for the SSH gateway, from the console.

For people who sign in to the console through an identity provider, and so have no password the
gateway could ask for. It works once, for minutes, from the address it was given to, and stands
for the sign-in the console already checked, second factor included.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime, timedelta

from src.core.client_ip import in_networks, parse_networks
from src.core.context import Actor
from src.models.base import utcnow
from src.repositories.identity.sso_repository import SsoRepository
from src.services.audit.audit_service import AuditService

_PREFIX = "once-"
_LASTS = timedelta(minutes=5)


def _hash(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


class GatewayPasswordService:
    def __init__(
        self,
        repo: SsoRepository,
        audit: AuditService,
        actor_for: Callable[[uuid.UUID, str | None], Awaitable[Actor | None]],
        trusted_proxies: Sequence[str] = (),
    ) -> None:
        self._repo = repo
        self._audit = audit
        self._actor_for = actor_for
        self._proxies = parse_networks(trusted_proxies)

    async def issue(self, actor: Actor) -> tuple[str, datetime]:
        password, until = _PREFIX + secrets.token_urlsafe(18), utcnow() + _LASTS
        await self._repo.add_password(_hash(password), actor.id, actor.source_ip, until)
        await self._audit.record(
            actor, "auth.gateway_password", object_type="user", object_id=actor.id
        )
        await self._repo.commit()
        return password, until

    async def take(self, username: str, password: str, source_ip: str | None) -> Actor | None:
        """Who it was given to, if it is good for this person here. None: check it as usual."""
        if not password.startswith(_PREFIX):
            return None
        taken = await self._repo.take_password(_hash(password))
        await self._repo.commit()
        if taken is None:
            return None
        proxied = in_networks(taken[1], self._proxies) and in_networks(source_ip, self._proxies)
        if taken[1] != source_ip and not proxied:
            return None
        actor = await self._actor_for(taken[0], source_ip)
        if actor is None or actor.username.lower() != username.lower():
            return None
        await self._audit.record(
            actor,
            "auth.login",
            object_type="user",
            object_id=actor.id,
            details={"channel": "ssh_gateway", "source": "one-time password"},
        )
        await self._repo.commit()
        return actor
