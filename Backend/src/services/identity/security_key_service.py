"""Security keys and passkeys (FIDO2 / WebAuthn).

A key signs a challenge together with the address the browser shows, so what it signs on a page
that only looks like PAMX is of no use here: a key is bound to the host name it was made at, and
the browser refuses to use it anywhere else. Browsers offer keys only on https addresses with a
name (and on localhost), never on a bare IP address.
"""

from __future__ import annotations

import ipaddress
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

import structlog
from fido2.server import Fido2Server, reject_cross_origin
from fido2.webauthn import (
    AttestedCredentialData,
    AuthenticationResponse,
    PublicKeyCredentialRpEntity,
    PublicKeyCredentialUserEntity,
    UserVerificationRequirement,
)

from src.contracts.dto.identity.mfa_dto import KeyAskDTO, SecurityKeyDTO
from src.contracts.dto.identity.user_dto import UserDTO
from src.errors.exceptions import AppError, ConflictError
from src.models.base import utcnow
from src.repositories.identity.security_key_repository import SecurityKeyRepository

logger = structlog.get_logger(__name__)

ADD, SIGN_IN, CONFIRM = "add", "sign_in", "confirm"
_OPEN = timedelta(minutes=5)
_MAX_KEYS = 20
# The password was the other factor; a PIN on top is up to the key.
_VERIFICATION = UserVerificationRequirement.PREFERRED


class KeysUnavailable(AppError):
    status_code = 422
    code = "security_keys_unavailable"


@dataclass(frozen=True)
class KeyAnswer:
    """What the browser returned for one challenge."""

    challenge_id: uuid.UUID
    response: dict[str, Any]


def host_of(origin: str | None) -> str:
    """The host name of the console's address, if keys can work there."""
    parts = urlsplit(origin or "")
    host = parts.hostname or ""
    local = host == "localhost" and parts.scheme == "http"
    try:
        ipaddress.ip_address(host)
        named = False
    except ValueError:
        named = bool(host)
    if not named or (parts.scheme != "https" and not local):
        raise KeysUnavailable(
            "Security keys work only when PAMX is opened at an https address with a name"
        )
    return host


def _server(origin: str) -> Fido2Server:
    return Fido2Server(
        PublicKeyCredentialRpEntity(id=host_of(origin), name="PAMX"),
        verify_origin=lambda said: said == origin,
        verify_top_origin=reject_cross_origin,
    )


class SecurityKeyService:
    def __init__(self, repo: SecurityKeyRepository) -> None:
        self._repo = repo

    async def keys(self, user_id: uuid.UUID) -> Sequence[SecurityKeyDTO]:
        return await self._repo.of(user_id)

    async def begin_adding(self, user: UserDTO, origin: str | None) -> KeyAskDTO:
        server, keys = _server(origin or ""), await self._repo.of(user.id)
        if len(keys) >= _MAX_KEYS:
            raise ConflictError(f"Nobody can have more than {_MAX_KEYS} keys")
        options, state = server.register_begin(
            PublicKeyCredentialUserEntity(
                id=user.id.bytes, name=user.username, display_name=user.full_name or user.username
            ),
            credentials=[AttestedCredentialData(k.credential) for k in keys],
            user_verification=_VERIFICATION,
        )
        return await self._ask(user.id, ADD, origin, options, state)

    async def begin(self, user_id: uuid.UUID, purpose: str, origin: str | None) -> KeyAskDTO:
        """Ask one of the user's keys to sign, for ``SIGN_IN`` or to ``CONFIRM`` a change."""
        server = _server(origin or "")
        keys = self._usable(await self._repo.of(user_id), server)
        if not keys:
            raise KeysUnavailable("None of your security keys was made for this address")
        options, state = server.authenticate_begin(
            [AttestedCredentialData(k.credential) for k in keys], user_verification=_VERIFICATION
        )
        return await self._ask(user_id, purpose, origin, options, state)

    async def add(self, user_id: uuid.UUID, name: str, answer: KeyAnswer) -> None:
        """Within the caller's transaction."""
        asked = await self._repo.answered(answer.challenge_id, user_id, ADD)
        if asked is None:
            raise KeysUnavailable("That took too long. Start again.")
        origin, state = asked
        try:
            made = _server(origin).register_complete(state, answer.response)
        except Exception as exc:  # the library raises many kinds on malformed answers
            logger.info("security_key_refused", reason=str(exc)[:200])
            raise KeysUnavailable("The browser's answer was not accepted. Try again.") from exc
        await self._repo.add(
            user_id=user_id,
            name=name,
            host=host_of(origin),
            credential=bytes(made.credential_data),
            credential_id=made.credential_data.credential_id,
            sign_count=made.counter,
        )

    async def check(self, user_id: uuid.UUID, purpose: str, answer: KeyAnswer) -> bool:
        """Whether one of the user's keys signed this challenge. Uses the challenge up."""
        asked = await self._repo.answered(answer.challenge_id, user_id, purpose)
        if asked is None:
            return False
        origin, state = asked
        server = _server(origin)
        keys = self._usable(await self._repo.of(user_id), server)
        try:
            signed = server.authenticate_complete(
                state, [AttestedCredentialData(k.credential) for k in keys], answer.response
            )
            count = AuthenticationResponse.from_dict(
                answer.response
            ).response.authenticator_data.counter
        except Exception as exc:  # the library raises many kinds on malformed answers
            logger.info("security_key_refused", reason=str(exc)[:200])
            return False
        key = next(k for k in keys if k.credential_id == signed.credential_id)
        if not await self._repo.used(key.id, count):
            logger.warning("security_key_copied", user=str(user_id), key=key.name)
            return False
        return True

    async def remove(self, user_id: uuid.UUID, key_id: uuid.UUID | None = None) -> None:
        await self._repo.remove(user_id, key_id)

    @staticmethod
    def _usable(keys: Sequence[SecurityKeyDTO], server: Fido2Server) -> list[SecurityKeyDTO]:
        return [k for k in keys if k.host == server.rp.id]

    async def _ask(self, user_id, purpose, origin, options, state) -> KeyAskDTO:
        challenge_id = await self._repo.ask(user_id, purpose, origin, state, utcnow() + _OPEN)
        await self._repo.commit()
        return KeyAskDTO(challenge_id, dict(options)["publicKey"])
