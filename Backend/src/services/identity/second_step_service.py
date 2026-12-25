"""The company's own system for the second step: a RADIUS server or Duo.

It stands beside people's own apps and keys: whoever has one may answer with either, which is
also the way in while the system is down. Nobody gets in without a second step because it is
down. Break-glass access still needs a second step of the person's own.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from src.contracts.dto.identity.second_step_dto import MoreDTO, SecondStepProviderDTO
from src.contracts.dto.identity.user_dto import UserDTO
from src.core import fips
from src.core.context import Actor
from src.errors.exceptions import AppError, ConflictError, NotFoundError
from src.repositories.identity.mfa_repository import MfaRepository
from src.repositories.identity.second_step_repository import SecondStepRepository
from src.repositories.identity.user_repository import UserRepository
from src.services.audit.audit_service import AuditService
from src.services.vault.vault_service import VaultService
from src.transport.second_step import Refused, Unavailable, radius
from src.transport.second_step.duo import HOST, Duo

SECRET = "second_step"
RADIUS, DUO = "radius", "duo"
_WHERE = ("kind", "servers", "api_host", "client_id")


class InvalidSecondStep(AppError):
    status_code = 422
    code = "invalid_second_step"


_NO_RADIUS = "RADIUS relies on MD5, which FIPS mode does not allow. Duo works"


def checked(values: dict[str, Any]) -> dict[str, Any]:
    """The values with what the kind does not use emptied, or InvalidSecondStep."""
    if values["kind"] == DUO:
        values["api_host"] = values["api_host"].lower()
        if not HOST.match(values["api_host"]):
            raise InvalidSecondStep("Duo's API hostname looks like api-1a2b3c4d.duosecurity.com")
        if not values["client_id"]:
            raise InvalidSecondStep("Give Duo's integration key")
        return {**values, "servers": [], "push_word": ""}
    if fips.enabled():
        raise InvalidSecondStep(_NO_RADIUS)
    if not values["servers"]:
        raise InvalidSecondStep("Give at least one RADIUS server")
    for server in values["servers"]:
        try:
            radius.parse_server(server)
        except ValueError as exc:
            raise InvalidSecondStep(str(exc)) from exc
    return {**values, "api_host": "", "client_id": ""}


class SecondStepService:
    def __init__(
        self,
        repo: SecondStepRepository,
        users: UserRepository,
        mfa: MfaRepository,
        vault: VaultService,
        audit: AuditService,
    ) -> None:
        self._repo = repo
        self._users = users
        self._mfa = mfa
        self._vault = vault
        self._audit = audit

    async def get(self) -> SecondStepProviderDTO | None:
        return await self._repo.get()

    async def covering(self, user: UserDTO) -> SecondStepProviderDTO | None:
        """The system, if it is there for this person."""
        provider = await self._repo.get()
        return provider if provider and self._covers(provider, user) else None

    @staticmethod
    def _covers(provider: SecondStepProviderDTO, user: UserDTO) -> bool:
        role = str(user.custom_role_id) if user.custom_role_id else str(user.role)
        return provider.enabled and (not provider.roles or role in provider.roles)

    # ── Asking ──

    async def ask(
        self,
        provider: SecondStepProviderDTO,
        user: UserDTO,
        *,
        code: str,
        state: str | None,
        source_ip: str | None,
    ) -> MoreDTO | str:
        """How the person passed, or what is asked next. An empty code asks their phone.
        Raises Refused or Unavailable. Leaves no transaction open while it waits, which can be
        more than a minute."""
        name = user.email if provider.send_name == "email" else user.username
        if not name:
            raise Refused("PAMX knows no e-mail address of yours, which this system goes by")
        if not code and not state and not provider.pushes:
            raise Refused("Type the code")
        secret = await self._vault.read(
            owner_type=SECRET, owner_id=provider.id, version=provider.secret_version
        )
        await self._repo.commit()
        if provider.kind == DUO:
            duo = Duo(provider.api_host, provider.client_id, secret)
            return await duo.ask(name, code, source_ip)
        if fips.enabled():
            raise Unavailable(_NO_RADIUS)
        servers, first, sent = provider.servers, 0, None
        if state:
            # A challenge goes on where it was begun.
            before = json.loads(state)
            first, sent = before["server"], bytes.fromhex(before["state"])
            servers = servers[first : first + 1]
        question = radius.Question(name, code or provider.push_word, source_ip, sent)
        more, number = await radius.ask(servers, secret, question, provider.timeout_seconds)
        if more is None:
            return "radius"
        return MoreDTO(more.prompt, json.dumps({"server": first + number, "state": more.state}))

    async def answered(self, provider: SecondStepProviderDTO, problem: str | None) -> None:
        """Keeps the trouble there was, for the settings page. In the caller's transaction."""
        if problem or provider.last_problem:
            await self._repo.problem(problem)

    # ── Settings ──

    async def save(self, actor: Actor, values: dict[str, Any]) -> SecondStepProviderDTO:
        """``secret``: a new one, or None to keep the one there is."""
        current = await self._repo.get()
        secret = values.pop("secret", None)
        values = checked(values)
        moved = current and any(values[f] != getattr(current, f) for f in _WHERE)
        if not secret and (current is None or moved):
            # Or whoever may edit this could have the stored secret used somewhere else.
            raise InvalidSecondStep(
                "Give the secret again when the server changes" if current else "Give the secret"
            )
        await self._keep_a_way_in(actor, values)
        if current is None:
            saved = await self._repo.create(values)
        else:
            saved = current.id
            await self._repo.update({**values, "last_problem": None, "last_problem_at": None})
        if secret:
            await self._vault.shred(SECRET, [saved])
            version = (current.secret_version if current else 0) + 1
            await self._vault.store(
                owner_type=SECRET,
                owner_id=saved,
                version=version,
                plaintext=secret,
                created_by=actor.id,
            )
            await self._repo.update({"secret_version": version})
        await self._record(actor, "second_step.save", saved, **values, secret_changed=bool(secret))
        return await self._repo.get()

    async def _keep_a_way_in(self, actor: Actor, values: dict[str, Any]) -> None:
        """A typing mistake here must not lock out the one who could correct it."""
        user = await self._users.get(actor.id)
        role = str(user.custom_role_id) if user.custom_role_id else str(user.role)
        if not values["enabled"] or (values["roles"] and role not in values["roles"]):
            return
        own = await self._mfa.get(actor.id)
        if own is None or not own.enabled:
            raise ConflictError(
                "This would apply to you too. Set up an authenticator app or a security key of "
                "your own first, so that you can still sign in if a setting here is wrong."
            )

    async def delete(self, actor: Actor) -> None:
        provider = await self._repo.get()
        if provider is None:
            raise NotFoundError("Nothing is set up")
        await self._vault.shred(SECRET, [provider.id])
        await self._repo.delete()
        await self._record(actor, "second_step.delete", provider.id, name=provider.name)

    async def test(self, actor: Actor, code: str, source_ip: str | None) -> str:
        """Asks about the administrator themselves."""
        provider = await self._repo.get()
        if provider is None:
            raise NotFoundError("Nothing is set up")
        user = await self._users.get(actor.id)
        try:
            passed = await self.ask(provider, user, code=code, state=None, source_ip=source_ip)
        except Refused as exc:
            return f"It answers, and refused you: {exc}"
        except Unavailable as exc:
            await self._repo.problem(str(exc))
            await self._repo.commit()
            raise InvalidSecondStep(str(exc)) from exc
        await self._repo.problem(None)
        await self._repo.commit()
        if isinstance(passed, MoreDTO):
            return f"It answers, and asks for more: {passed.prompt}"
        return "It works: you were let through"

    async def _record(
        self, actor: Actor, action: str, provider_id: uuid.UUID, /, **details: Any
    ) -> None:
        await self._audit.record(
            actor, action, object_type="second_step", object_id=provider_id, details=details
        )
        await self._repo.commit()
