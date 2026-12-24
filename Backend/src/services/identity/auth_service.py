"""Login (password, then MFA when on), token refresh, logout and password change.

Rules:
- Directory users (and unknown names, when a directory is on) are checked
  against LDAP; local accounts never are, so a directory cannot take one over.
- Repeated failures lock the account for a while; every failure is audited and
  the audit commits before the error is raised.
- Tokens carry the user's token_version; bumping it signs the user out
  everywhere (logout, password change, role change, MFA turned on).
"""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import timedelta

from src.contracts.dto.identity.mfa_dto import KeyAskDTO
from src.contracts.dto.identity.second_step_dto import MoreDTO
from src.contracts.dto.identity.token_dto import LoginResultDTO, TokenPairDTO
from src.contracts.dto.identity.user_dto import UserDTO
from src.core.config import Settings, resolve_jwt_secret
from src.core.context import Actor, SignIn
from src.core.enums import Role
from src.core.security import (
    burn_password_check,
    create_token,
    decode_token,
    hash_password,
    needs_rehash,
    sign_in_of,
    verify_password,
)
from src.core.tenant import current_tenant
from src.directory.ldap_client import DirectoryAuthFailed, normalise_dn
from src.errors.exceptions import (
    AccountLockedError,
    ConflictError,
    DirectoryUnavailable,
    UnauthorizedError,
)
from src.models import utcnow
from src.repositories.identity.connected_app_repository import ConnectedAppRepository
from src.repositories.identity.group_cache_repository import GroupCacheRepository
from src.repositories.identity.user_repository import UserRepository
from src.services.audit.audit_service import AuditService
from src.services.directory.directory_service import DirectoryService
from src.services.identity.mfa_service import MfaService, Proof
from src.services.identity.security_key_service import SIGN_IN, SecurityKeyService
from src.services.identity.sign_in_network_service import SignInNetworkService

_BAD_LOGIN = "Invalid username or password"


class AuthService:
    def __init__(
        self,
        users: UserRepository,
        mfa: MfaService,
        directory: DirectoryService,
        audit: AuditService,
        settings: Settings,
        group_cache: GroupCacheRepository,
        networks: SignInNetworkService,
        keys: SecurityKeyService,
        apps: ConnectedAppRepository,
    ) -> None:
        self._apps = apps
        self._users = users
        self._mfa = mfa
        self._directory = directory
        self._audit = audit
        self._settings = settings
        self._group_cache = group_cache
        self._networks = networks
        self._security_keys = keys

    def issue_tokens(self, user: UserDTO) -> TokenPairDTO:
        secret = resolve_jwt_secret(self._settings)
        access_ttl = timedelta(minutes=self._settings.jwt_access_minutes)
        return TokenPairDTO(
            access_token=create_token(
                secret=secret,
                user_id=user.id,
                token_version=user.token_version,
                token_type="access",
                tenant_id=current_tenant().tenant_id,
                ttl=access_ttl,
                sign_in=user.sign_in,
            ),
            refresh_token=create_token(
                secret=secret,
                user_id=user.id,
                token_version=user.token_version,
                token_type="refresh",
                tenant_id=current_tenant().tenant_id,
                ttl=timedelta(days=self._settings.jwt_refresh_days),
                sign_in=user.sign_in,
            ),
            expires_in=int(access_ttl.total_seconds()),
        )

    async def tokens_for(self, actor: Actor) -> TokenPairDTO:
        """Fresh tokens for a signed-in user (after their token_version changed)."""
        user = await self._users.get(actor.id)
        if user is None:
            raise UnauthorizedError("Session is no longer valid")
        return self.issue_tokens(replace(user, sign_in=actor.sign_in))

    async def authenticate(
        self, *, username: str, password: str, source_ip: str | None, channel: str = "web"
    ) -> UserDTO:
        """Check a password with lockout and auditing; commits, returns the user or raises."""
        # The row lock makes the failure counter exact under parallel guessing.
        user = await self._users.find_by_username(username, lock=True)
        actor = replace(
            Actor.of(user, source_ip)
            if user
            else Actor(id=None, username="", role=Role.USER, source_ip=source_ip),
            username=username[:150],  # as typed
        )
        now = utcnow()

        async def _fail(reason: str) -> None:
            await self._audit.record(
                actor,
                "auth.login",
                object_type="user" if user else None,
                object_id=user.id if user else None,
                outcome="failure",
                details={"reason": reason, "channel": channel},
            )
            await self._users.commit()

        # Directory users (and unknown names, when a directory is on) go to LDAP;
        # local accounts never do, so a directory cannot take one over.
        use_directory = (user is None or user.auth_source == "ldap") and (
            await self._directory.is_enabled()
        )

        if user is None and not use_directory:
            await burn_password_check(password)
            await _fail("unknown_user")
            raise UnauthorizedError(_BAD_LOGIN)

        if user is not None and user.locked_until and user.locked_until > now:
            await _fail("locked")
            raise AccountLockedError(
                "Account is temporarily locked after repeated failed logins",
                {"locked_until": user.locked_until.isoformat()},
            )

        reason = "bad_password"
        if use_directory:
            try:
                found = await self._directory.authenticate(username, password)
            except DirectoryAuthFailed as exc:
                password_ok, reason = False, f"directory: {exc}"
            except DirectoryUnavailable:
                await _fail("directory_unavailable")
                raise
            else:
                if user is None:
                    # The directory's canonical name may differ from what was typed.
                    user = await self._users.find_by_username(found.username, lock=True)
                    if user is not None and user.auth_source != "ldap":
                        await _fail("directory_name_taken_by_local_user")
                        raise UnauthorizedError(_BAD_LOGIN)
                user = await self._directory.upsert_user(user, found)
                # Safe memberships by directory group read this cache.
                await self._group_cache.store(user.id, (normalise_dn(g) for g in found.groups), now)
                actor = Actor.of(user, source_ip)
                password_ok = True
        elif user.auth_source != "local":
            # Directory switched off, or someone an identity provider signs in: no password works.
            await burn_password_check(password)
            password_ok = False
            reason = "directory_disabled" if user.auth_source == "ldap" else "signs_in_with_sso"
        else:
            password_ok = await verify_password(user.password_hash, password)

        if not password_ok or user is None or not user.is_active:
            if password_ok and user is not None:
                reason = "inactive"
            elif user is not None:
                failed = user.failed_logins + 1
                changes: dict = {"failed_logins": failed}
                if failed >= self._settings.login_max_failures:
                    changes["locked_until"] = now + timedelta(
                        minutes=self._settings.login_lockout_minutes
                    )
                    changes["failed_logins"] = 0
                    reason += " (locked)"
                await self._users.update(user.id, changes)
            await _fail(reason)
            raise UnauthorizedError(_BAD_LOGIN)

        if not await self._networks.allows(user, source_ip):
            # The same answer as a wrong password, so it does not confirm a stolen one.
            await _fail("address_not_allowed")
            raise UnauthorizedError(_BAD_LOGIN)

        success: dict = {"last_login_at": now}
        if not (await self._ways(user))[0]:
            # Else wrong codes would be forgotten with every new try of the right password.
            success |= {"failed_logins": 0, "locked_until": None}
        if user.auth_source == "local" and needs_rehash(user.password_hash):
            success["password_hash"] = await hash_password(password)
        user = await self._users.update(user.id, success)
        await self._audit.record(
            actor,
            "auth.login",
            object_type="user",
            object_id=user.id,
            details={"channel": channel, "source": user.auth_source},
        )
        await self._users.commit()
        return user

    async def refuse_company(
        self, *, company: str, username: str, password: str, source_ip: str | None
    ) -> None:
        """No such company (or it is suspended): the same answer, after the same time, as a
        wrong password. Audited in the default company, there being no other to audit it in."""
        await burn_password_check(password)
        await self._audit.record_alone(
            Actor(id=None, username=username[:150], role=Role.USER, source_ip=source_ip),
            "auth.login",
            outcome="failure",
            details={"reason": "unknown_company", "company": company[:40], "channel": "web"},
        )
        raise UnauthorizedError(_BAD_LOGIN)

    async def login(self, *, username: str, password: str, source_ip: str | None) -> LoginResultDTO:
        user = await self.authenticate(username=username, password=password, source_ip=source_ip)
        return await self._second_step(user)

    async def signed_in_elsewhere(
        self,
        user_id: uuid.UUID,
        *,
        source_ip: str | None,
        provider: str,
        lasts: timedelta,
        mfa_done: bool,
    ) -> LoginResultDTO:
        """The same as after a password, for someone an identity provider vouched for."""
        user = await self._users.get(user_id, lock=True)
        now = utcnow()
        if user is None or not user.is_active:
            raise UnauthorizedError("Session is no longer valid")
        actor = Actor.of(user, source_ip)
        locked = user.locked_until is not None and user.locked_until > now
        if locked or not await self._networks.allows(user, source_ip):
            await self._audit.record(
                actor,
                "auth.login",
                object_type="user",
                object_id=user.id,
                outcome="failure",
                details={
                    "reason": "locked" if locked else "address_not_allowed",
                    "provider": provider,
                    "channel": "web",
                },
            )
            await self._users.commit()
            if locked:
                raise AccountLockedError(
                    "Account is temporarily locked after repeated failed logins",
                    {"locked_until": user.locked_until.isoformat()},
                )
            raise UnauthorizedError("Your account cannot be used from this address")
        signed_in = SignIn(mfa_proven=mfa_done, ends=now + lasts)
        success: dict = {"last_login_at": now}
        if not (await self._ways(replace(user, sign_in=signed_in)))[0]:
            success["failed_logins"] = 0
        user = await self._users.update(user.id, success)
        await self._audit.record(
            actor,
            "auth.login",
            object_type="user",
            object_id=user.id,
            details={"channel": "web", "source": "sso", "provider": provider},
        )
        await self._users.commit()
        return await self._second_step(replace(user, sign_in=signed_in))

    async def _second_step(self, user: UserDTO) -> LoginResultDTO:
        methods, provider = await self._ways(user)
        if methods:
            return LoginResultDTO(
                mfa_required=True,
                mfa_token=self._half_way(user),
                mfa_methods=methods,
                mfa_provider=provider,
            )
        return LoginResultDTO(
            tokens=self.issue_tokens(user),
            mfa_enrollment_required=self._mfa.is_required(user),
        )

    async def _ways(self, user: UserDTO) -> tuple[tuple[str, ...], str | None]:
        return ((), None) if user.sign_in.mfa_proven else await self._mfa.methods(user)

    def _half_way(self, user: UserDTO, more: str | None = None) -> str:
        return create_token(
            secret=resolve_jwt_secret(self._settings),
            user_id=user.id,
            token_version=user.token_version,
            token_type="mfa",
            tenant_id=current_tenant().tenant_id,
            ttl=timedelta(minutes=self._settings.mfa_token_minutes),
            sign_in=user.sign_in,
            more=more,
        )

    async def _after_password(
        self, mfa_token: str, source_ip: str | None
    ) -> tuple[UserDTO, str | None]:
        """Whose second step this is, and where a RADIUS challenge is at."""
        claims = decode_token(
            mfa_token, secret=resolve_jwt_secret(self._settings), expected_type="mfa"
        )
        try:
            user_id = uuid.UUID(claims["sub"])
        except ValueError as exc:
            raise UnauthorizedError("Invalid token") from exc
        current = await self._users.get(user_id)
        if current is None or current.token_version != claims["tv"]:
            raise UnauthorizedError("Sign in again")
        await self.check_address(current, source_ip)
        return replace(current, sign_in=sign_in_of(claims)), claims.get("more")

    async def begin_key(
        self, *, mfa_token: str, origin: str | None, source_ip: str | None
    ) -> KeyAskDTO:
        user, _ = await self._after_password(mfa_token, source_ip)
        return await self._security_keys.begin(user.id, SIGN_IN, origin)

    async def complete_mfa(
        self, *, mfa_token: str, proof: Proof, source_ip: str | None
    ) -> LoginResultDTO:
        half, state = await self._after_password(mfa_token, source_ip)
        user = await self._mfa.answer(
            half.id, proof, source_ip=source_ip, channel="web", state=state
        )
        if isinstance(user, MoreDTO):
            return LoginResultDTO(
                mfa_required=True,
                mfa_token=self._half_way(half, user.state),
                mfa_methods=("passcode",),
                mfa_prompt=user.prompt,
            )
        sign_in = replace(half.sign_in, mfa_proven=user.sign_in.mfa_proven)
        return LoginResultDTO(tokens=self.issue_tokens(replace(user, sign_in=sign_in)))

    async def refresh(self, refresh_token: str, source_ip: str | None) -> TokenPairDTO:
        claims = decode_token(
            refresh_token, secret=resolve_jwt_secret(self._settings), expected_type="refresh"
        )
        try:
            user = await self._users.get(uuid.UUID(claims["sub"]))
        except ValueError as exc:
            raise UnauthorizedError("Invalid token") from exc
        await self._ensure_valid(user, claims)
        await self.check_address(user, source_ip)
        if app_id := sign_in_of(claims).app_id:
            await self._apps.used(app_id, source_ip)
            await self._apps.commit()
        return self.issue_tokens(replace(user, sign_in=sign_in_of(claims)))

    async def _ensure_valid(self, user: UserDTO | None, claims: dict) -> None:
        version = claims["tv"]
        if user is not None and (app_id := sign_in_of(claims).app_id):
            # A connected app: what it was connected at counts, and that it still is.
            app = await self._apps.live(app_id)
            version = app.token_version if app and app.user_id == user.id else None
        if user is None or not user.is_active or user.token_version != version:
            raise UnauthorizedError("Session is no longer valid")

    async def check_address(self, user: UserDTO, source_ip: str | None) -> None:
        if not await self._networks.allows(user, source_ip):
            raise UnauthorizedError("Your account cannot be used from this address")

    async def current_user(self, access_token: str, source_ip: str | None) -> UserDTO:
        """The active user an access token belongs to, or UnauthorizedError."""
        claims = decode_token(
            access_token, secret=resolve_jwt_secret(self._settings), expected_type="access"
        )
        try:
            user_id = uuid.UUID(claims["sub"])
        except ValueError as exc:
            raise UnauthorizedError("Invalid token") from exc
        user = await self._users.get(user_id)
        await self._ensure_valid(user, claims)
        await self.check_address(user, source_ip)
        return replace(user, sign_in=sign_in_of(claims))

    async def logout_everywhere(self, actor: Actor) -> None:
        """Invalidate every token issued to the user so far, but for the apps they connected:
        those are disconnected one by one."""
        user = await self._users.get(actor.id, lock=True)
        old, new = user.token_version, user.token_version + 1
        await self._users.update(actor.id, {"token_version": new})
        await self._apps.carry_along(actor.id, old, new)
        await self._audit.record(actor, "auth.logout", object_type="user", object_id=actor.id)
        await self._users.commit()

    async def change_password(self, actor: Actor, *, current: str, new: str) -> TokenPairDTO:
        user = await self._users.get(actor.id, lock=True)
        if user.auth_source != "local":
            raise ConflictError("Your password is managed by your company, not by PAMX")
        if not await verify_password(user.password_hash, current):
            await self._audit.record(
                actor,
                "auth.password_change",
                object_type="user",
                object_id=user.id,
                outcome="failure",
                details={"reason": "bad_current_password"},
            )
            await self._users.commit()
            raise UnauthorizedError("Current password is incorrect")
        user = await self._users.update(
            user.id,
            {"password_hash": await hash_password(new), "token_version": user.token_version + 1},
        )
        await self._audit.record(
            actor, "auth.password_change", object_type="user", object_id=user.id
        )
        await self._users.commit()
        return self.issue_tokens(replace(user, sign_in=actor.sign_in))
