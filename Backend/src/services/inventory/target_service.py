"""Targets: the devices, hosts and databases privileged accounts live on."""

from __future__ import annotations

import uuid

from src.contracts.dto.dashboard.stats_dto import TargetStatsDTO
from src.contracts.dto.inventory.target_dto import TargetDTO, TargetFilterDTO
from src.core.context import Actor
from src.core.enums import Platform, Protocol, SafePermission, default_port
from src.errors.exceptions import AppError, ForbiddenError, NotFoundError
from src.repositories.inventory.account_repository import AccountRepository
from src.repositories.inventory.changer_repository import ChangerRepository
from src.repositories.inventory.site_repository import SiteRepository
from src.repositories.inventory.target_repository import TargetRepository
from src.rotation.policy import PolicyError, apply_overrides, platform_default
from src.services.audit.audit_service import AuditService
from src.services.inventory.account_fields import shred_extras
from src.services.inventory.account_service import ACCOUNT_SECRET, ensure_no_active_checkouts
from src.services.safes.safe_access_service import SafeAccessService
from src.services.vault.vault_service import VaultService


class InvalidTargetPolicy(AppError):
    status_code = 422
    code = "invalid_policy"


def check_overrides(platform: str, overrides: dict | None) -> dict:
    """Policy overrides must give a safe, satisfiable policy for the platform."""
    overrides = {k: v for k, v in (overrides or {}).items() if v is not None}
    try:
        apply_overrides(platform_default(platform), overrides)
    except PolicyError as exc:
        raise InvalidTargetPolicy(f"Password policy override: {exc}") from exc
    return overrides


class TargetService:
    def __init__(
        self,
        targets: TargetRepository,
        accounts: AccountRepository,
        vault: VaultService,
        audit: AuditService,
        access: SafeAccessService,
        sites: SiteRepository,
        changers: ChangerRepository,
    ) -> None:
        self._targets = targets
        self._accounts = accounts
        self._vault = vault
        self._audit = audit
        self._access = access
        self._sites = sites
        self._changers = changers

    async def list(
        self, filters: TargetFilterDTO, *, page: int, page_size: int
    ) -> tuple[list[TargetDTO], int]:
        return await self._targets.list(filters, page=page, page_size=page_size)

    async def stats(self) -> TargetStatsDTO:
        return await self._targets.stats()

    async def get(self, target_id: uuid.UUID) -> TargetDTO:
        target = await self._targets.get(target_id)
        if target is None or target.owner_id is not None:  # personal entries stay hidden
            raise NotFoundError("Asset not found")
        return target

    async def find_by_name(self, name: str) -> TargetDTO | None:
        """The target with this name, ignoring case (how gateway logins name targets)."""
        return await self._targets.find_by_name(name)

    async def create(self, actor: Actor, values: dict) -> TargetDTO:
        await self.require_site(values.get("site_id"))
        await self._require_changer(
            values.get("changer_id"), values["platform"], values["protocol"]
        )
        port = values.pop("port", None)
        values["port"] = port or default_port(values["protocol"], values["platform"])
        values["policy_overrides"] = check_overrides(
            values["platform"], values.get("policy_overrides")
        )
        target = await self._targets.create(values)
        await self._audit.record(
            actor,
            "target.create",
            object_type="target",
            object_id=target.id,
            details={"name": target.name, "address": target.address, "platform": target.platform},
        )
        await self._targets.commit()
        return target

    async def require_site(self, site_id: uuid.UUID | None) -> None:
        if site_id is not None and not await self._sites.exists(site_id):
            raise NotFoundError("Site not found")

    async def _require_changer(
        self, changer_id: uuid.UUID | None, platform: str, protocol: str
    ) -> None:
        if changer_id is None:
            return
        if platform != Platform.GENERIC or protocol != Protocol.SSH:
            raise InvalidTargetPolicy(
                "A change script is only for assets of the platform Other, over SSH"
            )
        if not await self._changers.exists(changer_id):
            raise NotFoundError("Password changer not found")

    async def update(self, actor: Actor, target_id: uuid.UUID, changes: dict) -> TargetDTO:
        before = await self.get(target_id)
        await self.require_site(changes.get("site_id"))
        if {"changer_id", "platform", "protocol"} & set(changes):
            await self._require_changer(
                changes.get("changer_id", before.changer_id),
                changes.get("platform") or before.platform,
                changes.get("protocol") or before.protocol,
            )
        if "api_tls" in changes and changes["api_tls"] is None:
            changes.pop("api_tls")  # NOT NULL: an explicit null means "unchanged"
        if "web_login" in changes and changes["web_login"] is None:
            changes.pop("web_login")
        if "protocol" in changes and "port" not in changes:
            platform = changes.get("platform") or (await self.get(target_id)).platform
            changes["port"] = default_port(changes["protocol"], platform)
        if "policy_overrides" in changes or "platform" in changes:
            current = await self.get(target_id)
            changes["policy_overrides"] = check_overrides(
                changes.get("platform") or current.platform,
                changes.get("policy_overrides", current.policy_overrides),
            )
        target = await self._targets.update(target_id, changes)
        if target is None:
            raise NotFoundError("Asset not found")
        await self._audit.record(
            actor,
            "target.update",
            object_type="target",
            object_id=target.id,
            details={
                k: str(v) if not isinstance(v, bool | int | list | dict) else v
                for k, v in changes.items()
            },
        )
        await self._targets.commit()
        return target

    async def delete(self, actor: Actor, target_id: uuid.UUID) -> None:
        target = await self.get(target_id)
        accounts = await self._accounts.list_for_target(target_id)
        # Deleting a target deletes its accounts: that needs manage_accounts on every safe
        # they sit in (a safe the actor cannot see refuses as forbidden, not as missing).
        for safe_id in {a.safe_id for a in accounts}:
            perms = await self._access.permissions(actor, safe_id)
            if SafePermission.MANAGE_ACCOUNTS not in perms:
                raise ForbiddenError(
                    "This asset has credentials in folders you cannot manage; "
                    "move or delete them first"
                )
        account_ids = [a.id for a in accounts]
        await ensure_no_active_checkouts(self._accounts, account_ids)
        await self._vault.shred(ACCOUNT_SECRET, account_ids)
        await shred_extras(self._vault, self._accounts, account_ids)
        await self._targets.delete(target_id)
        # The target-level event (no safe), then one per affected safe listing only the
        # accounts removed from that safe, so each safe's audit trail shows its loss.
        await self._audit.record(
            actor,
            "target.delete",
            object_type="target",
            object_id=target_id,
            details={"name": target.name, "accounts_removed": len(account_ids)},
        )
        for safe_id in sorted({a.safe_id for a in accounts}, key=str):
            removed = [a for a in accounts if a.safe_id == safe_id]
            await self._audit.record(
                actor,
                "target.delete",
                object_type="target",
                object_id=target_id,
                safe_id=safe_id,
                details={
                    "name": target.name,
                    "accounts_removed": [
                        {"id": str(a.id), "username": a.username} for a in removed
                    ],
                },
            )
        await self._targets.commit()
