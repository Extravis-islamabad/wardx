"""The second step of signing in: an authenticator app, security keys, recovery codes.

Rules:
- A seed only counts once the user confirms it with a code; confirming signs
  out sessions that never proved a second factor.
- Each TOTP step works once (a conditional update, so two concurrent logins
  with the same code cannot both win); each recovery code works once.
- Security keys (security_key_service.py) stand beside the app or in its place.
- Whoever already has a second step proves it before they add another or remove one, so a
  stolen session cannot make itself at home.
- Failed codes count toward the same lockout as failed passwords, and the
  failure audit commits before the error is raised.
- Roles in ``mfa_required_roles`` cannot turn MFA off, and neither can a holder
  of break-glass access (it requires MFA); an administrator revokes it first.
- An administrator's MFA reset of a break-glass holder revokes the grant in the
  same transaction (audited, high alert).
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta

from src.contracts.dto.identity.mfa_dto import KeyAskDTO, MfaStatusDTO, UserMfaDTO
from src.contracts.dto.identity.user_dto import UserDTO
from src.core import totp
from src.core.config import Settings
from src.core.context import Actor
from src.core.permissions import DIRECT_GRANT_ONLY
from src.errors.exceptions import (
    AccountLockedError,
    ConflictError,
    NotFoundError,
    UnauthorizedError,
)
from src.models import utcnow
from src.repositories.identity.mfa_repository import MfaRepository
from src.repositories.identity.user_repository import UserRepository
from src.services.audit.audit_service import AuditService
from src.services.identity.role_guard import ensure_may_manage
from src.services.identity.security_key_service import (
    CONFIRM,
    SIGN_IN,
    KeyAnswer,
    SecurityKeyService,
)
from src.services.identity.user_grant_service import UserGrantService
from src.services.vault.vault_service import VaultService

MFA_SECRET = "mfa_totp"
_NOT_PROVEN = "That code or key is not valid"


@dataclass(frozen=True)
class Proof:
    """That a signed-in user has their second step at hand: a code, or a key's signature."""

    code: str | None = None
    key: KeyAnswer | None = None


class MfaService:
    def __init__(
        self,
        mfa: MfaRepository,
        users: UserRepository,
        vault: VaultService,
        audit: AuditService,
        settings: Settings,
        grants: UserGrantService,
        keys: SecurityKeyService,
    ) -> None:
        self._mfa = mfa
        self._users = users
        self._vault = vault
        self._audit = audit
        self._settings = settings
        self._grants = grants
        self._security_keys = keys

    def is_required(self, who: UserDTO | Actor) -> bool:
        if who.sign_in.mfa_proven:
            return False  # the identity provider asked for it
        return who.role_requires_mfa or who.role in self._settings.mfa_required_roles

    async def is_enabled(self, user_id: uuid.UUID) -> bool:
        row = await self._mfa.get(user_id)
        return bool(row and row.enabled)

    async def status(self, user: UserDTO) -> MfaStatusDTO:
        row = await self._mfa.get(user.id)
        return MfaStatusDTO(
            enabled=bool(row and row.enabled),
            app=bool(row and row.totp_on),
            pending=bool(row and row.secret_version and not row.totp_on),
            required=self.is_required(user),
            recovery_codes_left=await self._mfa.unused_code_count(user.id),
        )

    # ── Enrolment ──

    async def methods(self, user_id: uuid.UUID) -> list[str]:
        """What the user can answer the second step with, beside recovery codes."""
        row = await self._mfa.get(user_id)
        if row is None or not row.enabled:
            return []
        keys = await self._security_keys.keys(user_id)
        return [*(["app"] if row.totp_on else []), *(["key"] if keys else [])]

    async def start_enrolment(self, actor: Actor, proof: Proof) -> tuple[str, str]:
        """New seed for the user's authenticator; active only after confirm_enrolment."""
        row = await self._mfa.get(actor.id, lock=True)
        if row is not None and row.totp_on:
            raise ConflictError("MFA is already on; turn it off first to re-enrol")
        await self._prove(actor, proof)
        seed = totp.new_seed()
        version = await self._vault.next_version(MFA_SECRET, actor.id)
        await self._vault.store(
            owner_type=MFA_SECRET,
            owner_id=actor.id,
            version=version,
            plaintext=seed,
            created_by=actor.id,
        )
        if row is None:
            await self._mfa.create(
                {"user_id": actor.id, "secret_version": version, "enabled": False}
            )
        else:
            await self._mfa.update(actor.id, {"secret_version": version})
        await self._audit.record(actor, "mfa.enrol_start", object_type="user", object_id=actor.id)
        await self._mfa.commit()
        return seed, totp.provisioning_uri(seed, account=actor.username)

    async def confirm_enrolment(self, actor: Actor, code: str) -> list[str]:
        row = await self._mfa.get(actor.id, lock=True)
        if row is None or row.totp_on or not row.secret_version:
            raise ConflictError("Start MFA set-up first")
        step = totp.match_step(await self._seed(row), code)
        if step is None:
            raise UnauthorizedError("That code is not valid; check the time on your phone")
        await self._mfa.update(actor.id, {"totp_on": True, "last_used_step": step})
        codes = await self._turn_on(actor, first=not row.enabled)
        await self._audit.record(
            actor,
            "mfa.enable",
            object_type="user",
            object_id=actor.id,
            details={"method": "app"},
        )
        await self._mfa.commit()
        return codes

    async def add_key(self, actor: Actor, name: str, answer: KeyAnswer) -> list[str]:
        """Finish adding a security key; recovery codes if it is the first second step."""
        row = await self._mfa.get(actor.id, lock=True)
        await self._security_keys.add(actor.id, name, answer)
        if row is None:
            await self._mfa.create({"user_id": actor.id, "secret_version": 0, "enabled": False})
        codes = await self._turn_on(actor, first=row is None or not row.enabled)
        await self._audit.record(
            actor,
            "mfa.enable",
            object_type="user",
            object_id=actor.id,
            details={"method": "key", "name": name},
        )
        await self._mfa.commit()
        return codes

    async def begin_key(self, actor: Actor, origin: str | None, proof: Proof) -> KeyAskDTO:
        await self._prove(actor, proof)
        user = await self._users.get(actor.id)
        return await self._security_keys.begin_adding(user, origin)

    async def remove_key(self, actor: Actor, key_id: uuid.UUID, proof: Proof) -> None:
        row = await self._mfa.get(actor.id, lock=True)
        keys = await self._security_keys.keys(actor.id)
        key = next((k for k in keys if k.id == key_id), None)
        if row is None or key is None:
            raise NotFoundError("Security key not found")
        if len(keys) == 1 and not row.totp_on:
            raise ConflictError(
                "This is your only second step. Add another first, or turn two-step sign-in off."
            )
        await self._prove(actor, proof)
        await self._security_keys.remove(actor.id, key_id)
        await self._audit.record(
            actor,
            "mfa.key_remove",
            object_type="user",
            object_id=actor.id,
            details={"name": key.name},
        )
        await self._mfa.commit()

    async def _turn_on(self, actor: Actor, *, first: bool) -> list[str]:
        if not first:
            return []
        await self._mfa.update(actor.id, {"enabled": True, "enrolled_at": utcnow()})
        user = await self._users.get(actor.id, lock=True)
        # Sessions from before MFA was on did not prove a second factor.
        await self._users.update(actor.id, {"token_version": user.token_version + 1})
        return await self._replace_recovery_codes(actor.id)

    async def _prove(self, actor: Actor, proof: Proof, *, allow_recovery: bool = True) -> None:
        """For whoever has a second step already."""
        if not await self.is_enabled(actor.id):
            return
        user = await self._users.get(actor.id, lock=True)
        self._refuse_locked(user)
        if proof.key is not None:
            good = await self._security_keys.check(actor.id, CONFIRM, proof.key)
        elif proof.code:
            good = await self._check_code(actor.id, proof.code, allow_recovery=allow_recovery)
        else:
            good = False
        if not good:
            await self._failed(user)
            await self._mfa.commit()
            raise UnauthorizedError(_NOT_PROVEN)

    async def regenerate_recovery_codes(self, actor: Actor, proof: Proof) -> list[str]:
        if not await self.is_enabled(actor.id):
            raise UnauthorizedError(_NOT_PROVEN)
        await self._prove(actor, proof, allow_recovery=False)
        codes = await self._replace_recovery_codes(actor.id)
        await self._audit.record(
            actor, "mfa.recovery_regenerate", object_type="user", object_id=actor.id
        )
        await self._mfa.commit()
        return codes

    # ── Verification ──

    async def verify_login_code(
        self, *, user_id: uuid.UUID, code: str, source_ip: str | None, channel: str
    ) -> UserDTO:
        """Second login step, with the same lockout as passwords. Commits."""

        async def check() -> str | None:
            return await self._check_code(user_id, code)

        return await self._second_step(user_id, check, source_ip, channel)

    async def verify_login_key(
        self, *, user_id: uuid.UUID, answer: KeyAnswer, source_ip: str | None
    ) -> UserDTO:
        async def check() -> str | None:
            return "key" if await self._security_keys.check(user_id, SIGN_IN, answer) else None

        return await self._second_step(user_id, check, source_ip, "web")

    async def _second_step(
        self,
        user_id: uuid.UUID,
        check: Callable[[], Awaitable[str | None]],
        source_ip: str | None,
        channel: str,
    ) -> UserDTO:
        user = await self._users.get(user_id, lock=True)
        if user is None or not user.is_active:
            raise UnauthorizedError("Session is no longer valid")
        actor = Actor.of(user, source_ip)
        self._refuse_locked(user)
        kind = await check()
        if kind is None:
            await self._failed(user)
            await self._audit.record(
                actor,
                "auth.mfa",
                object_type="user",
                object_id=user.id,
                outcome="failure",
                details={"channel": channel},
            )
            await self._users.commit()
            raise UnauthorizedError("That code or key was not accepted")
        user = await self._users.update(user.id, {"failed_logins": 0, "last_login_at": utcnow()})
        await self._audit.record(
            actor,
            "auth.mfa",
            object_type="user",
            object_id=user.id,
            details={"channel": channel, "method": kind},
        )
        await self._users.commit()
        return user

    # ── Turning it off ──

    async def disable_self(self, actor: Actor, proof: Proof) -> None:
        user = await self._users.get(actor.id, lock=True)
        if self.is_required(user):
            raise ConflictError("Your role requires MFA; it cannot be turned off")
        if await self._grants.codenames(actor.id) & DIRECT_GRANT_ONLY:
            raise ConflictError(
                "You hold break-glass access, which requires MFA. Ask another administrator "
                "to revoke it before turning MFA off."
            )
        if not await self.is_enabled(actor.id):
            raise UnauthorizedError(_NOT_PROVEN)
        await self._prove(actor, proof)
        await self._remove(actor.id)
        await self._audit.record(actor, "mfa.disable", object_type="user", object_id=actor.id)
        await self._mfa.commit()

    async def admin_reset(self, actor: Actor, user_id: uuid.UUID) -> None:
        """For a user who lost their phone and recovery codes. They re-enrol at next login."""
        user = await self._users.get(user_id, lock=True)
        if user is None:
            raise NotFoundError("User not found")
        ensure_may_manage(actor, user, await self._grants.codenames(user_id))
        await self._remove(user_id)
        await self._users.update(user_id, {"token_version": user.token_version + 1})
        await self._audit.record(
            actor,
            "mfa.reset",
            object_type="user",
            object_id=user_id,
            details={"username": user.username},
        )
        # Break-glass requires MFA: the grant goes with it.
        await self._grants.revoke_after_mfa_reset(actor, user_id, user.username)
        await self._mfa.commit()

    # ── Internals ──

    @staticmethod
    def _refuse_locked(user: UserDTO) -> None:
        if user.locked_until and user.locked_until > utcnow():
            raise AccountLockedError(
                "Account is temporarily locked after repeated failed logins",
                {"locked_until": user.locked_until.isoformat()},
            )

    async def _failed(self, user: UserDTO) -> None:
        """Counts like a wrong password, so that codes cannot be tried one after another."""
        changes: dict = {"failed_logins": user.failed_logins + 1}
        if changes["failed_logins"] >= self._settings.login_max_failures:
            changes = {
                "failed_logins": 0,
                "locked_until": utcnow() + timedelta(minutes=self._settings.login_lockout_minutes),
            }
        await self._users.update(user.id, changes)

    async def _seed(self, row: UserMfaDTO) -> str:
        return await self._vault.read(
            owner_type=MFA_SECRET, owner_id=row.user_id, version=row.secret_version
        )

    async def _replace_recovery_codes(self, user_id: uuid.UUID) -> list[str]:
        codes = totp.new_recovery_codes()
        await self._mfa.replace_recovery_codes(user_id, [totp.hash_recovery(c) for c in codes])
        return codes

    async def _check_code(
        self, user_id: uuid.UUID, code: str, *, allow_recovery: bool = True
    ) -> str | None:
        """'totp' or 'recovery' when the code is good (and now spent); None otherwise."""
        row = await self._mfa.get(user_id)
        if row is None or not row.enabled:
            return None
        if row.totp_on:
            step = totp.match_step(await self._seed(row), code, after=row.last_used_step)
            if step is not None:
                return "totp" if await self._mfa.claim_step(user_id, step) else None
        if allow_recovery and await self._mfa.use_recovery_code(
            user_id, totp.hash_recovery(code), utcnow()
        ):
            return "recovery"
        return None

    async def _remove(self, user_id: uuid.UUID) -> None:
        await self._mfa.delete_for_user(user_id)
        await self._security_keys.remove(user_id)
        await self._vault.shred(MFA_SECRET, [user_id])
