"""Registering what runs as an account, so that it gets each new password.

Needs manage_accounts on the account, and on the administrator account PAMX signs in to the
computer with. A domain account's password would leave for another computer than its own, so
that also needs retrieve: whoever controls that computer can read it there.
"""

from __future__ import annotations

import uuid

from src.contracts.dto.inventory.account_dto import AccountDTO
from src.contracts.dto.rotation.dependency_dto import DependencyDTO, FoundUsesDTO
from src.contracts.dto.rotation.rotation_dto import RotationTargetDTO
from src.core.context import Actor
from src.core.enums import Platform, SafePermission
from src.errors.exceptions import ConflictError, NotFoundError
from src.models import utcnow
from src.repositories.rotation.dependency_repository import DependencyRepository
from src.repositories.rotation.rotation_account_repository import RotationAccountRepository
from src.rotation.drivers.base import Credential, DriverError
from src.services.audit.audit_service import AuditService
from src.services.inventory.account_service import ACCOUNT_SECRET, AccountService
from src.services.rotation.dependency_hosts import DependencyHosts, Runner
from src.services.vault.vault_service import VaultService

Use = tuple[str, str]


class DependencyService:
    def __init__(
        self,
        dependencies: DependencyRepository,
        accounts: RotationAccountRepository,
        account_service: AccountService,
        vault: VaultService,
        audit: AuditService,
        hosts: DependencyHosts,
        *,
        enabled: bool,
    ) -> None:
        self._dependencies = dependencies
        self._accounts = accounts
        self._account_service = account_service
        self._vault = vault
        self._audit = audit
        self._hosts = hosts
        self._enabled = enabled

    async def list(self, actor: Actor, account_id: uuid.UUID) -> list[DependencyDTO]:
        await self._account_service.get_visible(actor, account_id)
        return await self._dependencies.for_account(account_id)

    async def _manageable(self, actor: Actor, account_id: uuid.UUID) -> AccountDTO:
        account = await self._account_service.get(account_id)
        await self._account_service.authorise(actor, account, SafePermission.MANAGE_ACCOUNTS)
        return account

    async def _host(
        self, actor: Actor, account: AccountDTO, target_id: uuid.UUID, via_id: uuid.UUID
    ) -> tuple[RotationTargetDTO, AccountDTO]:
        """The computer and the account to sign in there with, if the actor may use both."""
        platform = account.target.platform
        if platform not in (Platform.WINDOWS, Platform.ACTIVE_DIRECTORY):
            raise ConflictError("Only Windows and Active Directory credentials have dependencies")
        if account.secret_type != "password":
            raise ConflictError("Only credentials with a password have dependencies")
        if platform == Platform.WINDOWS and target_id != account.target_id:
            raise ConflictError("A local account can only be used on its own computer")
        if target_id != account.target_id:
            await self._account_service.authorise(actor, account, SafePermission.RETRIEVE)
        via = await self._manageable(actor, via_id)
        if via.target_id != target_id:
            raise ConflictError(
                "The credential to sign in with must be a credential on that computer"
            )
        host = await self._accounts.target(target_id)
        if host is None:
            raise NotFoundError("Asset not found")
        why = self._hosts.refusal(host, await self._accounts.get(via_id))
        if why:
            raise ConflictError(why)
        return host, via

    async def find(
        self, actor: Actor, account_id: uuid.UUID, target_id: uuid.UUID, via_id: uuid.UUID
    ) -> FoundUsesDTO:
        """Look on the computer for what runs as the account."""
        if not self._enabled:
            raise ConflictError("Rotation is switched off on this PAMX instance")
        account = await self._manageable(actor, account_id)
        host, via = await self._host(actor, account, target_id, via_id)
        runner = Runner(
            await self._accounts.get(account_id), await self._accounts.target_of(account_id)
        )
        secret = await self._vault.read(
            owner_type=ACCOUNT_SECRET, owner_id=via.id, version=via.secret_version
        )
        await self._audit.record(
            actor,
            "dependency.sign_in",
            object_type="account",
            object_id=via.id,
            safe_id=via.safe_id,
            details={"for_account_id": str(account_id), "target": host.name},
        )
        await self._dependencies.commit()  # nothing stays open while the computer answers
        try:
            return await self._hosts.find(runner, host, Credential(via.username, secret))
        except DriverError as exc:
            raise ConflictError(exc.result.detail or str(exc.result.outcome)) from exc

    async def add(
        self,
        actor: Actor,
        account_id: uuid.UUID,
        target_id: uuid.UUID,
        via_id: uuid.UUID,
        uses: list[Use],
        *,
        restart: bool,
    ) -> list[DependencyDTO]:
        """Register them. They are taken to have the current password already."""
        account = await self._manageable(actor, account_id)
        host, via = await self._host(actor, account, target_id, via_id)
        added = await self._dependencies.add(
            [
                {
                    "id": uuid.uuid4(),
                    "account_id": account_id,
                    "target_id": target_id,
                    "via_account_id": via_id,
                    "kind": kind,
                    "name": name,
                    "restart": restart,
                    "applied_version": account.secret_version,
                    "created_by": actor.id,
                }
                for kind, name in dict.fromkeys(uses)
            ]
        )
        if added:
            await self._record(
                actor,
                account,
                "dependency.add",
                target=host.name,
                signs_in_as=via.username,
                uses=[f"{kind}:{name}" for kind, name in added],
            )
        await self._dependencies.commit()
        return await self._dependencies.for_account(account_id)

    async def _one(
        self, actor: Actor, account_id: uuid.UUID, dependency_id: uuid.UUID
    ) -> tuple[AccountDTO, DependencyDTO]:
        account = await self._manageable(actor, account_id)
        for dep in await self._dependencies.for_account(account_id):
            if dep.id == dependency_id:
                return account, dep
        raise NotFoundError("Dependency not found")

    async def set_restart(
        self, actor: Actor, account_id: uuid.UUID, dependency_id: uuid.UUID, restart: bool
    ) -> list[DependencyDTO]:
        account, dep = await self._one(actor, account_id, dependency_id)
        await self._dependencies.update(dep.id, {"restart": restart})
        await self._record(
            actor, account, "dependency.change", dependency=dep.label, restart=restart
        )
        await self._dependencies.commit()
        return await self._dependencies.for_account(account_id)

    async def update_now(
        self, actor: Actor, account_id: uuid.UUID, dependency_id: uuid.UUID
    ) -> list[DependencyDTO]:
        """Give it the current password (again) with the next tick."""
        account, dep = await self._one(actor, account_id, dependency_id)
        if account.sync_status in ("unknown", "out_of_sync"):
            raise ConflictError("Verify the credential first: its stored password may be wrong")
        await self._dependencies.update(
            dep.id, {"applied_version": 0, "attempts": 0, "not_before": utcnow()}
        )
        await self._record(actor, account, "dependency.update_request", dependency=dep.label)
        await self._dependencies.commit()
        return await self._dependencies.for_account(account_id)

    async def remove(self, actor: Actor, account_id: uuid.UUID, dependency_id: uuid.UUID) -> None:
        account, dep = await self._one(actor, account_id, dependency_id)
        await self._dependencies.delete(dep.id)
        await self._record(actor, account, "dependency.remove", dependency=dep.label)
        await self._dependencies.commit()

    async def _record(self, actor: Actor, account: AccountDTO, action: str, **details) -> None:
        await self._audit.record(
            actor,
            action,
            object_type="account",
            object_id=account.id,
            safe_id=account.safe_id,
            details=details,
        )
