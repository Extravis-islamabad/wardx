"""Personal folders: one per person, for passwords only they use.

- The folder is made when its owner first asks for it, under the "Personal folders" folder,
  whose policies it follows. Its owner may list, reveal and change what is in it. Nobody can
  be added, and it cannot be moved or renamed; an administrator may switch it off.
- An entry is an account on a target of its own that only this service makes. It is kept and
  revealed like any password (check-outs, audit), but never opened, rotated or scanned: an
  ordinary user must not choose where PAMX connects to.
- Nothing moves in or out. An administrator who may manage a password but not see it could
  otherwise move it here and read it.
- Break-glass reaches it like every folder, for when its owner has left.
"""

from __future__ import annotations

import uuid

from src.contracts.dto.inventory.account_dto import AccountDTO
from src.contracts.dto.safes.safe_dto import SafeDTO
from src.core.context import Actor
from src.core.enums import PERSONAL_ROOT_ID, Platform, PrincipalType, Protocol, SafePermission
from src.errors.exceptions import ForbiddenError, NotFoundError
from src.repositories.inventory.target_repository import TargetRepository
from src.repositories.safes.folder_repository import FolderRepository
from src.repositories.safes.safe_member_repository import SafeMemberRepository
from src.repositories.safes.safe_repository import SafeRepository
from src.services.audit.audit_service import AuditService
from src.services.inventory.account_service import AccountService
from src.services.safes.policy_inheritance import PolicyInheritance

ROOT_NAME = "Personal folders"
OWNER_PERMISSIONS = sorted(
    p.value for p in (SafePermission.LIST, SafePermission.RETRIEVE, SafePermission.MANAGE_ACCOUNTS)
)


class PersonalFolderService:
    def __init__(
        self,
        safes: SafeRepository,
        folders: FolderRepository,
        members: SafeMemberRepository,
        targets: TargetRepository,
        accounts: AccountService,
        policies: PolicyInheritance,
        audit: AuditService,
    ) -> None:
        self._safes = safes
        self._folders = folders
        self._members = members
        self._targets = targets
        self._accounts = accounts
        self._policies = policies
        self._audit = audit

    async def folder(self, actor: Actor) -> SafeDTO:
        """The actor's own folder, made now if they have none yet."""
        mine = await self._safes.owned_by(actor.id)
        if mine is not None:
            return mine
        await self._folders.lock_moves()  # also: two first requests at once make one folder
        mine = await self._safes.owned_by(actor.id)
        if mine is not None:
            await self._safes.commit()
            return mine
        if await self._safes.get(PERSONAL_ROOT_ID) is None:
            await self._safes.create(
                {
                    "id": PERSONAL_ROOT_ID,
                    "permission_source_id": PERSONAL_ROOT_ID,
                    "name": await self._safes.free_name(None, ROOT_NAME),
                    "description": "Everyone's own folder; its policies apply to all of them.",
                }
            )
        safe_id = await self._safes.create(
            {
                "parent_id": PERSONAL_ROOT_ID,
                "name": await self._safes.free_name(PERSONAL_ROOT_ID, actor.username),
                "owner_id": actor.id,
                "created_by": actor.id,
            }
        )
        await self._policies.place(safe_id, PERSONAL_ROOT_ID, True)
        await self._members.create(
            {
                "safe_id": safe_id,
                "principal_type": PrincipalType.USER.value,
                "principal_key": str(actor.id),
                "permissions": OWNER_PERMISSIONS,
                "created_by": actor.id,
            }
        )
        await self._audit.record(
            actor,
            "safe.create",
            object_type="safe",
            object_id=safe_id,
            safe_id=safe_id,
            details={"personal": True, "permissions": OWNER_PERMISSIONS},
        )
        await self._safes.commit()
        return await self._safes.get(safe_id)

    async def add(
        self,
        actor: Actor,
        *,
        name: str,
        address: str,
        username: str,
        secret: str,
        description: str | None,
    ) -> AccountDTO:
        folder = await self.folder(actor)
        target = await self._targets.create(
            {
                "name": name,
                "address": address,
                "platform": Platform.GENERIC.value,
                "protocol": Protocol.HTTPS.value,
                "port": 443,
                "owner_id": actor.id,
            }
        )
        return await self._accounts.create(
            actor,
            {
                "target_id": target.id,
                "safe_id": folder.id,
                "username": username,
                "description": description,
                "exclusive_checkout": False,
                "max_checkout_minutes": 60,
            },
            secret,
            personal=True,
        )

    async def _mine(self, actor: Actor, account_id: uuid.UUID) -> AccountDTO:
        """The actor's own entry; anything else does not exist here."""
        account = await self._accounts.get(account_id)
        folder = await self._safes.owned_by(actor.id)
        if folder is None or account.safe_id != folder.id:
            raise NotFoundError("Entry not found")
        if not folder.is_active:
            raise ForbiddenError("Your folder has been switched off by an administrator")
        return account

    async def change(self, actor: Actor, account_id: uuid.UUID, changes: dict) -> AccountDTO:
        account = await self._mine(actor, account_id)
        secret = changes.pop("secret", None)
        about = {k: changes.pop(k) for k in ("name", "address") if changes.get(k) is not None}
        if about:
            await self._targets.update(account.target_id, about)
        if secret:
            await self._accounts.set_secret(actor, account_id, secret)
        # Recorded as an account change even when only the entry's name or address differs.
        return await self._accounts.update(actor, account_id, changes, also=about)

    async def remove(self, actor: Actor, account_id: uuid.UUID) -> None:
        await self._mine(actor, account_id)
        await self._accounts.delete(actor, account_id)
