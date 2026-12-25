"""Extra locks: credentials that open only with the lock password of one of their people.

PAMX keeps no key to them. So it cannot connect with such a credential, change its password on
the system or hand it to an application, and a forgotten lock password is not recoverable: only
another member can let the person in again.
"""

from __future__ import annotations

import asyncio
import base64
import uuid
from datetime import timedelta

from src.contracts.dto.inventory.account_dto import AccountDTO
from src.contracts.dto.vault.extra_lock_dto import ExtraLockDTO, LockPersonDTO
from src.core.context import Actor
from src.core.enums import SafePermission
from src.errors.exceptions import AppError, ConflictError, ForbiddenError, NotFoundError
from src.models.base import utcnow
from src.repositories.inventory.account_file_repository import AccountFileRepository
from src.repositories.inventory.account_repository import AccountRepository
from src.repositories.vault.extra_lock_repository import ExtraLockRepository
from src.services.audit.audit_service import AuditService
from src.services.inventory.account_service import ACCOUNT_SECRET, AccountService
from src.services.vault.vault_service import VaultService
from src.vault import extra_lock
from src.vault.envelope import VaultIntegrityError

LOCK_KEY = "lock_key"
_TRIES = 5
_PAUSE = timedelta(minutes=15)


class LockPasswordNeeded(ConflictError):
    code = "extra_lock_password"


class WrongLockPassword(ForbiddenError):
    code = "wrong_lock_password"


class LockPaused(AppError):
    status_code = 429
    code = "lock_paused"


def _member_aad(lock_id: uuid.UUID, user_id: uuid.UUID) -> bytes:
    return f"member:{lock_id}:{user_id}".encode()


class ExtraLockService:
    def __init__(
        self,
        repo: ExtraLockRepository,
        accounts: AccountService,
        account_rows: AccountRepository,
        files: AccountFileRepository,
        vault: VaultService,
        audit: AuditService,
    ) -> None:
        self._repo = repo
        self._accounts = accounts
        self._account_rows = account_rows
        self._files = files
        self._vault = vault
        self._audit = audit

    # ── One's own lock password ──

    async def has_password(self, actor: Actor) -> bool:
        return await self._repo.key(actor.id) is not None

    async def set_password(self, actor: Actor, new: str, current: str | None) -> None:
        """The first one, or a new one in place of ``current``."""
        if await self._repo.key(actor.id) is None:
            private, public = extra_lock.new_pair()
            version = await self._seal_private(actor, new, private)
            await self._repo.add_key(actor.id, public, version)
            action = "lock_password.set"
        else:
            private = await self._private(actor, current)
            version = await self._seal_private(actor, new, private)
            await self._repo.update_key(actor.id, {"secret_version": version})
            action = "lock_password.change"
        await self._record(actor, action, "user", actor.id)

    async def forget_password(self, actor: Actor) -> None:
        """For a forgotten one: they leave every lock and can start again."""
        if await self._repo.key(actor.id, lock=True) is None:
            raise NotFoundError("You have no lock password")
        mine = [k for k in await self._repo.list() if any(m.id == actor.id for m in k.members)]
        for lock in mine:
            await self._repo.hold(lock.id)
        for lock in await self._repo.list():
            if [m.id for m in lock.members] == [actor.id] and lock.credentials:
                raise ConflictError(
                    f"Nobody else can open “{lock.name}”: its credentials would be lost. "
                    "Take the lock off them first"
                )
        await self._vault.shred(LOCK_KEY, [actor.id])
        await self._repo.delete_key(actor.id)
        await self._record(
            actor, "lock_password.forget", "user", actor.id, left=[k.name for k in mine]
        )

    async def _seal_private(self, actor: Actor, password: str, private: bytes) -> int:
        aad = str(actor.id).encode()
        sealed = await asyncio.to_thread(extra_lock.seal_with_password, password, private, aad)
        await self._vault.shred(LOCK_KEY, [actor.id])
        await self._vault.store(
            owner_type=LOCK_KEY,
            owner_id=actor.id,
            version=1,
            plaintext=base64.b64encode(sealed).decode(),
            created_by=actor.id,
        )
        return 1

    async def _private(self, actor: Actor, password: str | None) -> bytes:
        """The person's private key. Wrong passwords are counted, and after a few there is a
        pause: whoever took over a session must not be able to guess."""
        key = await self._repo.key(actor.id, lock=True)
        if key is None:
            raise ForbiddenError("Set a lock password first, on your Security page")
        if key.locked_until and key.locked_until > utcnow():
            raise LockPaused("Too many wrong lock passwords. Try again in a few minutes")
        if not password:
            raise LockPasswordNeeded("There is an extra lock: give your lock password")
        sealed = await self._vault.read(
            owner_type=LOCK_KEY, owner_id=actor.id, version=key.secret_version
        )
        try:
            private = await asyncio.to_thread(
                extra_lock.open_with_password,
                password,
                base64.b64decode(sealed),
                str(actor.id).encode(),
            )
        except VaultIntegrityError as exc:
            failed = key.failed_attempts + 1
            pause = failed >= _TRIES
            await self._repo.update_key(
                actor.id,
                {
                    "failed_attempts": 0 if pause else failed,
                    "locked_until": utcnow() + _PAUSE if pause else None,
                },
            )
            await self._record(actor, "lock_password.wrong", "user", actor.id, paused=pause)
            raise WrongLockPassword("The lock password is wrong") from exc
        if key.failed_attempts or key.locked_until:
            await self._repo.update_key(actor.id, {"failed_attempts": 0, "locked_until": None})
        return private

    # ── Locks ──

    async def list(self) -> list[ExtraLockDTO]:
        return await self._repo.list()

    async def people(self) -> list[LockPersonDTO]:
        return await self._repo.people()

    async def create(
        self, actor: Actor, name: str, description: str | None, password: str
    ) -> ExtraLockDTO:
        """Whoever makes one is its first member, and proves that they know their password."""
        await self._private(actor, password)
        mine = await self._repo.key(actor.id)
        lock_id = uuid.uuid4()
        private, public = extra_lock.new_pair()
        await self._repo.create(
            {
                "id": lock_id,
                "name": name.strip(),
                "description": description,
                "public_key": public,
                "created_by": actor.id,
            }
        )
        await self._let_in(lock_id, actor.id, mine.public_key, private)
        await self._record(actor, "extra_lock.create", "extra_lock", lock_id, name=name.strip())
        return await self._get(lock_id)

    async def delete(self, actor: Actor, lock_id: uuid.UUID) -> None:
        await self._repo.hold(lock_id)
        lock = await self._get(lock_id)
        if lock.credentials:
            raise ConflictError("Credentials are under this lock. Take it off them first")
        await self._repo.delete(lock_id)
        await self._record(actor, "extra_lock.delete", "extra_lock", lock_id, name=lock.name)

    async def add_member(
        self, actor: Actor, lock_id: uuid.UUID, user_id: uuid.UUID, password: str
    ) -> ExtraLockDTO:
        lock = await self._get(lock_id)
        private = await self._lock_private(actor, lock.id, lock.name, password)
        await self._repo.hold(lock_id)
        if any(m.id == user_id for m in (await self._get(lock_id)).members):
            raise ConflictError("They can open this lock already")
        theirs = await self._repo.key(user_id)
        if theirs is None:
            raise ConflictError("They have to set a lock password first, on their Security page")
        await self._let_in(lock_id, user_id, theirs.public_key, private)
        await self._record(
            actor,
            "extra_lock.member_add",
            "extra_lock",
            lock_id,
            name=lock.name,
            user_id=str(user_id),
        )
        return await self._get(lock_id)

    async def remove_member(
        self, actor: Actor, lock_id: uuid.UUID, user_id: uuid.UUID
    ) -> ExtraLockDTO:
        await self._repo.hold(lock_id)
        lock = await self._get(lock_id)
        if all(m.id != user_id for m in lock.members):
            raise NotFoundError("They are not one of this lock's people")
        if len(lock.members) == 1 and lock.credentials:
            raise ConflictError("Nobody else can open this lock: its credentials would be lost")
        await self._repo.remove_member(lock_id, user_id)
        await self._record(
            actor,
            "extra_lock.member_remove",
            "extra_lock",
            lock_id,
            name=lock.name,
            user_id=str(user_id),
        )
        return await self._get(lock_id)

    async def _get(self, lock_id: uuid.UUID) -> ExtraLockDTO:
        found = await self._repo.list(lock_id)
        if not found:
            raise NotFoundError("Extra lock not found")
        return found[0]

    async def _let_in(
        self, lock_id: uuid.UUID, user_id: uuid.UUID, public: bytes, private: bytes
    ) -> None:
        sealed = extra_lock.seal_for(public, private, _member_aad(lock_id, user_id))
        await self._repo.add_member(lock_id, user_id, sealed)

    async def _lock_private(
        self, actor: Actor, lock_id: uuid.UUID, name: str, password: str | None
    ) -> bytes:
        sealed = await self._repo.sealed_key(lock_id, actor.id)
        if sealed is None:
            raise ForbiddenError(f"You are not one of the people of the extra lock “{name}”")
        mine = await self._private(actor, password)
        return extra_lock.open_with(mine, sealed, _member_aad(lock_id, actor.id))

    # ── Credentials ──

    async def open(self, actor: Actor, account: AccountDTO, password: str | None) -> str:
        """A locked credential's password in clear. The caller has checked everything else."""
        lock = account.extra_lock
        private = await self._lock_private(actor, lock.id, lock.name, password)
        sealed = await self._vault.read(
            owner_type=ACCOUNT_SECRET,
            owner_id=account.id,
            version=account.secret_version,
            locked=True,
        )
        return extra_lock.unlock_text(private, sealed, str(account.id).encode())

    async def lock(
        self, actor: Actor, account_id: uuid.UUID, lock_id: uuid.UUID, password: str
    ) -> AccountDTO:
        account = await self._mine_to_manage(actor, account_id)
        if account.extra_lock:
            raise ConflictError("It has an extra lock already; take that off first")
        self._check_free(account)
        if await self._files.of_account(account_id):
            raise ConflictError("Files kept with it would stay readable. Remove them first")
        if await self._repo.used_elsewhere(account_id):
            raise ConflictError("PAMX itself signs in with it, to repair another credential")
        lock = await self._get(lock_id)
        await self._lock_private(actor, lock_id, lock.name, password)
        public = await self._repo.public_key(lock_id)
        text = await self._vault.read(
            owner_type=ACCOUNT_SECRET, owner_id=account_id, version=account.secret_version
        )
        sealed = extra_lock.lock_text(public, text, str(account_id).encode())
        await self._put(
            actor,
            account,
            sealed,
            {
                "extra_lock_id": lock_id,
                "rotation_interval_days": None,
                "rotate_after_use": False,
                "sync_status": "unknown",
            },
        )
        return await self._locked(actor, "extra_lock.put_on", account, lock.name)

    async def unlock(
        self, actor: Actor, account_id: uuid.UUID, password: str | None, *, discard: bool
    ) -> AccountDTO:
        """Take the lock off. ``discard``: without a password, and the stored secret is gone."""
        account = await self._mine_to_manage(actor, account_id)
        if account.extra_lock is None:
            raise ConflictError("It has no extra lock")
        name = account.extra_lock.name
        if discard:
            await self._vault.shred(ACCOUNT_SECRET, [account_id])
            await self._account_rows.update(
                account_id, {"extra_lock_id": None, "secret_version": 0, "secret_updated_at": None}
            )
            return await self._locked(actor, "extra_lock.discard", account, name)
        text = await self.open(actor, account, password)
        await self._put(actor, account, text, {"extra_lock_id": None})
        return await self._locked(actor, "extra_lock.take_off", account, name)

    async def _mine_to_manage(self, actor: Actor, account_id: uuid.UUID) -> AccountDTO:
        account = await self._accounts.get(account_id, lock=True)
        await self._accounts.authorise(actor, account, SafePermission.MANAGE_ACCOUNTS)
        # Whoever may not see the password does not get it by putting a lock of their own on it.
        await self._accounts.authorise(actor, account, SafePermission.RETRIEVE)
        if account.active_checkouts:
            raise ConflictError("Somebody is using it; give back or end the access first")
        return account

    @staticmethod
    def _check_free(account: AccountDTO) -> None:
        if account.target.personal:
            raise ConflictError("Your own entries are for you alone already")
        if not account.has_secret:
            raise ConflictError("Store its password first")
        if account.secret_fields:
            raise ConflictError("Its other secret fields would stay readable. Clear them first")
        if account.rotation_status != "idle":
            raise ConflictError("Its password is being changed right now; try again later")

    async def _put(self, actor: Actor, account: AccountDTO, text: str, changes: dict) -> None:
        """Every earlier version goes: it would still hold the password the other way."""
        version = await self._vault.next_version(ACCOUNT_SECRET, account.id)
        await self._vault.shred(ACCOUNT_SECRET, [account.id])
        await self._vault.store(
            owner_type=ACCOUNT_SECRET,
            owner_id=account.id,
            version=version,
            plaintext=text,
            created_by=actor.id,
        )
        await self._account_rows.update(
            account.id, {**changes, "secret_version": version, "risk_checked_version": version}
        )

    async def _locked(
        self, actor: Actor, action: str, account: AccountDTO, name: str
    ) -> AccountDTO:
        await self._record(
            actor, action, "account", account.id, safe_id=account.safe_id, extra_lock=name
        )
        return await self._accounts.get(account.id)

    async def _record(
        self,
        actor: Actor,
        action: str,
        object_type: str,
        object_id: uuid.UUID,
        /,
        safe_id: uuid.UUID | None = None,
        **details,
    ) -> None:
        await self._audit.record(
            actor,
            action,
            object_type=object_type,
            object_id=object_id,
            safe_id=safe_id,
            details=details,
        )
        await self._repo.commit()
