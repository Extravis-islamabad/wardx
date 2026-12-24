"""Signing in through an identity provider.

1. The console makes a secret, keeps it in the browser's tab and starts with its hash.
2. The provider sends the browser back with an answer for the state PAMX gave out. It is checked
   here, once, and the browser gets a code.
3. The console hands in code and secret, and gets the same as after a password.

So an answer works only in the browser that asked for it, and tokens never stand in an address.
Whoever PAMX does not know yet gets a user on the first sign-in; the provider's own identifier of
a person decides who they are afterwards, never their name.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import timedelta
from typing import Any

import structlog

from src.contracts.dto.identity.sso_dto import SsoPersonDTO, SsoProviderDTO, SsoSignInDTO
from src.contracts.dto.identity.token_dto import LoginResultDTO
from src.contracts.dto.identity.user_dto import UserDTO
from src.core.context import Actor
from src.core.enums import Role, SsoKind
from src.core.tenant import current_tenant
from src.directory.ldap_client import normalise_dn, resolve_role
from src.errors.exceptions import AppError, NotFoundError, UnauthorizedError
from src.models.base import utcnow
from src.repositories.identity.group_cache_repository import GroupCacheRepository
from src.repositories.identity.sso_repository import SsoRepository
from src.repositories.identity.user_repository import UserRepository
from src.services.audit.audit_service import AuditService
from src.services.identity.auth_service import AuthService
from src.services.identity.sso_provider_service import SsoProviderService
from src.transport.sso import oidc, saml
from src.transport.sso.claims import SsoError

logger = structlog.get_logger(__name__)

SSO = "sso"
# Never verifies: argon2 rejects it as a malformed hash.
_NO_PASSWORD = "!sso"
_BEGIN = timedelta(minutes=10)
_FINISH = timedelta(minutes=2)
_MAX_BEGUN = 50
_EXPIRED = "This sign-in is over. Start again."
_SEPARATOR = "."
_FORBIDDEN = set("%/\\:")  # they mean something in the gateway's login names


class TooManySignIns(AppError):
    status_code = 429
    code = "too_many_sign_ins"


class ProviderDown(AppError):
    status_code = 502
    code = "sso_provider_down"


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _named(random: str) -> str:
    """With the company in front, so its database can be asked. A SAML RelayState may have 80
    characters: 32, 1 and 43."""
    return f"{current_tenant().tenant_id.hex}{_SEPARATOR}{random}"


def named_tenant(value: object) -> uuid.UUID | None:
    """The company a state or code belongs to."""
    if not isinstance(value, str):
        return None
    try:
        return uuid.UUID(hex=value.partition(_SEPARATOR)[0])
    except ValueError:
        return None


class SsoService:
    def __init__(
        self,
        repo: SsoRepository,
        providers: SsoProviderService,
        users: UserRepository,
        groups: GroupCacheRepository,
        auth: AuthService,
        audit: AuditService,
    ) -> None:
        self._repo = repo
        self._providers = providers
        self._users = users
        self._groups = groups
        self._auth = auth
        self._audit = audit

    # ── Out ──

    async def begin(self, provider_id: uuid.UUID, challenge: str, source_ip: str | None) -> str:
        """Where to send the browser."""
        provider = await self._repo.provider(provider_id)
        if provider is None or not provider.enabled:
            raise NotFoundError("This way to sign in no longer exists")
        if await self._repo.begun_from(source_ip) >= _MAX_BEGUN:
            await self._repo.commit()
            raise TooManySignIns("Too many sign-ins were started from here. Wait some minutes.")
        state = _named(secrets.token_urlsafe(32))
        nonce, code_verifier = f"_{secrets.token_hex(20)}", None
        if provider.kind == SsoKind.OIDC:
            code_verifier = secrets.token_urlsafe(48)
        await self._repo.begin(
            provider_id=provider.id,
            state_hash=_hash(state),
            challenge=challenge,
            nonce=nonce,
            code_verifier=code_verifier,
            source_ip=source_ip,
            expires_at=utcnow() + _BEGIN,
        )
        await self._repo.commit()
        if provider.kind == SsoKind.SAML:
            return saml.sign_in_url(provider, state, nonce)
        try:
            return await oidc.sign_in_url(provider, state, nonce, code_verifier)
        except SsoError as exc:
            await self._problem(provider, str(exc))
            raise ProviderDown(
                f"{provider.name} cannot be reached now. Tell your administrator."
            ) from exc

    # ── Back ──

    async def returned(
        self, kind: SsoKind, state: str, answer: str, problem: str | None, source_ip: str | None
    ) -> str:
        """The code the console collects the outcome with, good or bad."""
        begun = await self._repo.returned(_hash(state))
        await self._repo.commit()
        if begun is None:
            raise SsoError(_EXPIRED)
        provider = await self._providers.get(begun.provider_id)
        code = _named(secrets.token_urlsafe(32))
        try:
            if provider.kind != kind or not provider.enabled:
                raise SsoError(_EXPIRED)
            if problem:
                raise SsoError(f"{provider.name} refused the sign-in: {problem[:200]}")
            person = await self._person(provider, begun, answer)
            user = await self._user(provider, person, source_ip)
        except (SsoError, AppError) as exc:
            await self._repo.rollback()
            reason = exc.message if isinstance(exc, AppError) else str(exc)
            logger.warning("sso_refused", provider=provider.name, reason=reason)
            await self._refused(provider, reason, source_ip)
            outcome: dict[str, Any] = {"problem": reason}
        else:
            outcome = {"user_id": user.id}
        await self._repo.outcome(begun.id, _FINISH, code_hash=_hash(code), **outcome)
        await self._repo.commit()
        return code

    async def _person(
        self, provider: SsoProviderDTO, begun: SsoSignInDTO, answer: str
    ) -> SsoPersonDTO:
        if provider.kind == SsoKind.SAML:
            return saml.person(provider, answer, begun.nonce)
        secret = await self._providers.secret(provider)
        await self._repo.rollback()  # no transaction stays open while the other side answers
        return await oidc.person(provider, secret, answer, begun.nonce, begun.code_verifier)

    async def _user(
        self, provider: SsoProviderDTO, person: SsoPersonDTO, source_ip: str | None
    ) -> UserDTO:
        role = resolve_role(
            person.groups,
            tuple(
                (
                    m["group"],
                    uuid.UUID(m["custom_role_id"]) if m.get("custom_role_id") else m["role"],
                )
                for m in provider.role_mappings
            ),
            provider.default_role,
        )
        subject = person.subject[:500]
        user_id = await self._repo.linked(provider.id, subject)
        user = await self._users.get(user_id, lock=True) if user_id else None
        if user is None:
            user = await self._first_time(provider, person, subject, role, source_ip)
        elif user.auth_source == SSO:
            user = await self._refresh(user, person, role)
        if not user.is_active:
            raise SsoError("Your PAMX user is switched off")
        if user.auth_source == SSO:
            # Memberships of folders by group read this.
            groups = (normalise_dn(g) for g in person.groups)
            await self._groups.store(user.id, groups, utcnow())
        return user

    @staticmethod
    def _profile(person: SsoPersonDTO, role: str | uuid.UUID | None) -> dict[str, Any]:
        if role is None:
            raise SsoError("None of your groups may use PAMX")
        custom = isinstance(role, uuid.UUID)
        return {
            "role": Role.USER.value if custom else str(role),
            "custom_role_id": role if custom else None,
            "email": person.email[:255] if person.email else None,
            "full_name": person.full_name[:255] if person.full_name else None,
        }

    async def _first_time(
        self,
        provider: SsoProviderDTO,
        person: SsoPersonDTO,
        subject: str,
        role: str | uuid.UUID | None,
        source_ip: str | None,
    ) -> UserDTO:
        name = person.username
        if len(name) > 150 or not name.isprintable() or set(name) & _FORBIDDEN:
            raise SsoError(f"PAMX cannot use the user name {name[:150]!r}")
        user = await self._users.find_by_username(name, lock=True)
        if user is not None:
            if not provider.link_existing:
                raise SsoError(f"There already is a PAMX user {user.username}")
            if user.auth_source == SSO:
                user = await self._refresh(user, person, role)
            action, details = "sso.link", {"source": user.auth_source}
        else:
            user = await self._users.create(
                {
                    "username": name,
                    "password_hash": _NO_PASSWORD,
                    "auth_source": SSO,
                    **self._profile(person, role),
                }
            )
            action, details = "user.create", {"role": user.custom_role_name or user.role}
        await self._repo.link(provider.id, subject, user.id)
        await self._audit.record(
            Actor.of(user, source_ip),
            action,
            object_type="user",
            object_id=user.id,
            details={"username": user.username, "provider": provider.name, **details},
        )
        return user

    async def _refresh(
        self, user: UserDTO, person: SsoPersonDTO, role: str | uuid.UUID | None
    ) -> UserDTO:
        profile = self._profile(person, role)
        if (user.role, user.custom_role_id) != (profile["role"], profile["custom_role_id"]):
            # A role change ends existing sessions, like an admin edit would.
            profile["token_version"] = user.token_version + 1
        return await self._users.update(user.id, profile)

    async def _problem(self, provider: SsoProviderDTO, problem: str) -> None:
        await self._repo.rollback()
        await self._repo.save(
            provider.id, {"last_problem": problem[:1000], "last_problem_at": utcnow()}
        )
        await self._repo.commit()

    async def _refused(self, provider: SsoProviderDTO, problem: str, source_ip: str | None) -> None:
        await self._problem(provider, problem)
        await self._audit.record(
            Actor(id=None, username="", role=Role.USER, source_ip=source_ip),
            "auth.login",
            outcome="failure",
            details={"reason": problem[:500], "provider": provider.name, "channel": "web"},
        )

    # ── In ──

    async def finish(self, code: str, secret: str, source_ip: str | None) -> LoginResultDTO:
        done = await self._repo.finished(_hash(code))
        await self._repo.commit()
        digest = hashlib.sha256(secret.encode()).digest()
        proof = base64.urlsafe_b64encode(digest).decode().rstrip("=")
        if done is None or not hmac.compare_digest(proof.encode(), done.challenge.encode()):
            raise UnauthorizedError(_EXPIRED)
        if done.problem or done.user_id is None:
            raise UnauthorizedError(done.problem or _EXPIRED)
        provider = await self._providers.get(done.provider_id)
        return await self._auth.signed_in_elsewhere(
            done.user_id,
            source_ip=source_ip,
            provider=provider.name,
            lasts=timedelta(hours=provider.session_hours),
            mfa_done=provider.mfa_done,
        )
