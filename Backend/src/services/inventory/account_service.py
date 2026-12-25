"""Privileged accounts, including storing their secrets in the vault.

Safe rules (docs/phase1/SAFES_AND_APPROVALS.md):
- Listing and reading show only accounts in safes where the caller holds
  ``list``; any other account reads as 404.
- Creating, editing, setting a secret and deleting need ``manage_accounts`` on
  the account's safe, and on the destination safe too when an edit moves it.
- New accounts without a safe go into the Default safe (still needing
  ``manage_accounts`` there).
- A password account never stores an empty (or blank) password: PAMX refuses it.
  Existing empty ones are flagged high_risk_empty_password by the scheduler's scan.
- A reconcile account (rotation) is another password account on the same target that
  is not itself reconciled through this one.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import replace
from urllib.parse import urlsplit

from src.contracts.dto.dashboard.stats_dto import AccountStatsDTO
from src.contracts.dto.inventory.account_dto import AccountDTO, AccountFilterDTO
from src.contracts.dto.inventory.template_dto import RevealedFieldDTO
from src.core.context import Actor
from src.core.enums import DEFAULT_SAFE_ID, Platform, SafePermission, SecretType
from src.errors.exceptions import AppError, ConflictError, NotFoundError
from src.models import utcnow
from src.repositories.inventory.account_repository import AccountRepository
from src.repositories.inventory.target_repository import TargetRepository
from src.services.audit.audit_service import AuditService
from src.services.inventory.account_fields import AccountFields
from src.services.inventory.snmp_secrets import InvalidSnmpSecret, is_snmp, snmp_document
from src.services.safes.safe_access_service import SafeAccessService
from src.services.vault.vault_service import VaultService
from src.vault.extra_lock import lock_text

# vault.secrets owner_type for account credentials.
ACCOUNT_SECRET = "account"
PERSONAL_ONLY = "Credentials cannot move into or out of a personal folder"
HIGH_RISK_EMPTY_PASSWORD = "high_risk_empty_password"


class EmptySecretRefused(AppError):
    status_code = 422
    code = "empty_secret"


def host_of(address: str) -> str:
    """The host name in an address, which may be a whole web address."""
    try:
        found = urlsplit(address if "://" in address else f"//{address}").hostname
    except ValueError:
        return ""
    return (found or "").lower()


async def ensure_no_active_checkouts(
    accounts: AccountRepository, account_ids: Sequence[uuid.UUID]
) -> None:
    if any((await accounts.active_checkout_counts(account_ids)).values()):
        raise ConflictError("Somebody is using it; give back or end the access first")


def secret_text(secret_type: str, value: str | None, snmp: dict | None) -> str | None:
    """What is sealed for an account: the value as given, or the canonical SNMP document.
    SNMP accounts take only the structured form, every other type only a plain value."""
    if is_snmp(secret_type):
        if value is not None:
            raise InvalidSnmpSecret("SNMP accounts take a structured 'snmp' secret")
        return snmp_document(secret_type, snmp) if snmp is not None else None
    if snmp is not None:
        raise InvalidSnmpSecret("Only snmp_v2c and snmp_v3 accounts take an 'snmp' secret")
    return value


class AccountService:
    def __init__(
        self,
        accounts: AccountRepository,
        targets: TargetRepository,
        vault: VaultService,
        audit: AuditService,
        access: SafeAccessService,
        fields: AccountFields,
    ) -> None:
        self._accounts = accounts
        self._targets = targets
        self._vault = vault
        self._audit = audit
        self._access = access
        self._fields = fields

    async def list(
        self, actor: Actor, filters: AccountFilterDTO, *, page: int, page_size: int
    ) -> tuple[list[AccountDTO], int]:
        visible = await self._access.listable_safe_ids(actor)
        filters = replace(filters, safe_ids=visible, viewer_id=actor.id)
        return await self._accounts.list(filters, page=page, page_size=page_size)

    async def for_site(self, actor: Actor, host: str) -> list[AccountDTO]:
        """The accounts for exactly this host: a longer name around it is another site."""
        rows, _ = await self.list(actor, AccountFilterDTO(search=host), page=1, page_size=200)
        return [a for a in rows if host_of(a.target.address) == host]

    async def stats(self, actor: Actor) -> AccountStatsDTO:
        """KPI counts over the accounts ``list`` would show this actor."""
        return await self._accounts.stats(await self._access.listable_safe_ids(actor))

    async def list_any_safe(
        self,
        actor: Actor,
        filters: AccountFilterDTO,
        *,
        page: int,
        page_size: int,
        reason: str | None = None,
    ) -> tuple[list[AccountDTO], int]:
        """Every account, whatever its safe: only for break-glass holders (the router gates).
        Every call is audited (who, when, the filters and an optional reason); no alert."""
        rows, total = await self._accounts.list(
            replace(filters, safe_ids=None), page=page, page_size=page_size
        )
        await self._audit.record(
            actor,
            "account.emergency_list",
            object_type="account",
            details={
                "search": filters.search,
                "target_id": str(filters.target_id) if filters.target_id else None,
                "page": page,
                "page_size": page_size,
                "reason": reason,
                "results": total,
            },
        )
        await self._accounts.commit()
        return rows, total

    async def listable_safe_ids(self, actor: Actor) -> frozenset[uuid.UUID]:
        return await self._access.listable_safe_ids(actor)

    async def safe_ids_for(self, account_ids: list[uuid.UUID]) -> dict[uuid.UUID, uuid.UUID]:
        return await self._accounts.safe_ids_for(account_ids)

    async def get_visible(self, actor: Actor, account_id: uuid.UUID) -> AccountDTO:
        """The account, if the actor may list its safe; otherwise 404."""
        account = await self.get(account_id)
        await self._access.require(actor, account.safe_id)
        return account

    async def authorise(
        self, actor: Actor, account: AccountDTO, *any_of: SafePermission
    ) -> frozenset[str]:
        """The actor's permissions on the account's safe: 404 unlisted, 403 lacking any_of."""
        return await self._access.require(actor, account.safe_id, *any_of)

    async def _manageable(
        self, actor: Actor, account_id: uuid.UUID, *, lock: bool = True
    ) -> AccountDTO:
        account = await self.get(account_id, lock=lock)
        await self.authorise(actor, account, SafePermission.MANAGE_ACCOUNTS)
        return account

    async def get(self, account_id: uuid.UUID, *, lock: bool = False) -> AccountDTO:
        account = await self._accounts.get(account_id, lock=lock)
        if account is None:
            raise NotFoundError("Credential not found")
        return account

    async def list_for_target(self, target_id: uuid.UUID) -> list[AccountDTO]:
        return await self._accounts.list_for_target(target_id)

    async def create(
        self,
        actor: Actor,
        values: dict,
        secret: str | None,
        snmp: dict | None = None,
        template_id: uuid.UUID | None = None,
        field_values: dict[str, str | None] | None = None,
        *,
        personal: bool = False,
    ) -> AccountDTO:
        values = {**values, "safe_id": values.get("safe_id") or DEFAULT_SAFE_ID}
        template = await self._fields.template(template_id) if template_id else None
        if template:
            values["secret_type"] = template.secret_type
        secret = secret_text(str(values.get("secret_type") or "password"), secret, snmp)
        await self._access.require(
            actor, values["safe_id"], SafePermission.MANAGE_ACCOUNTS, what="Safe"
        )
        target = await self._targets.get(values["target_id"])
        if target is None or (target.owner_id is not None and not personal):
            raise NotFoundError("Asset not found")
        if not personal and await self._access.is_personal(values["safe_id"]):
            raise ConflictError(PERSONAL_ONLY)
        account_id = await self._accounts.create(values)
        if secret:
            await self._store_secret(actor, await self.get(account_id, lock=True), secret)
        if template or field_values:
            account = await self.get(account_id, lock=True)
            await self._fields.apply(actor, account, template, field_values or {})
        await self._audit.record(
            actor,
            "account.create",
            object_type="account",
            object_id=account_id,
            safe_id=values["safe_id"],
            details={
                "target_id": str(values["target_id"]),
                "safe_id": str(values["safe_id"]),
                "username": values["username"],
                "with_secret": bool(secret),
                "template": template.name if template else None,
            },
        )
        await self._accounts.commit()
        return await self.get(account_id)

    async def update(
        self,
        actor: Actor,
        account_id: uuid.UUID,
        changes: dict,
        *,
        also: dict | None = None,
    ) -> AccountDTO:
        """``also``: what the caller changed next to the account, for the audit event."""
        account = await self._manageable(actor, account_id)
        if changes.get("safe_id") is None:
            changes.pop("safe_id", None)
        elif changes["safe_id"] != account.safe_id:
            # Moving: the destination safe must be manageable too.
            await self._access.require(
                actor, changes["safe_id"], SafePermission.MANAGE_ACCOUNTS, what="Safe"
            )
            if account.target.personal or await self._access.is_personal(changes["safe_id"]):
                raise ConflictError(PERSONAL_ONLY)
        else:
            changes.pop("safe_id")
        if changes.get("reconcile_account_id") is not None:
            await self._check_reconcile(account, changes["reconcile_account_id"])
        if account.extra_lock and (
            changes.get("rotation_interval_days") or changes.get("rotate_after_use")
        ):
            raise ConflictError("PAMX cannot change a password under an extra lock")
        await self._accounts.update(account_id, changes)
        details = {k: str(v) if isinstance(v, uuid.UUID) else v for k, v in changes.items()}
        details.update(also or {})
        if "safe_id" in changes:
            details["from_safe_id"] = str(account.safe_id)
        await self._audit.record(
            actor,
            "account.update",
            object_type="account",
            object_id=account_id,
            # A move is recorded in the safe the account left (details name the target).
            safe_id=account.safe_id,
            details=details,
        )
        await self._accounts.commit()
        return await self.get(account_id)

    async def set_secret(
        self, actor: Actor, account_id: uuid.UUID, value: str | None, snmp: dict | None = None
    ) -> AccountDTO:
        account = await self._manageable(actor, account_id)
        text = secret_text(account.secret_type, value, snmp)
        if text is None:
            raise InvalidSnmpSecret("Give the secret: 'value', or 'snmp' for SNMP accounts")
        version = await self._store_secret(actor, account, text)
        await self._audit.record(
            actor,
            "secret.set",
            object_type="account",
            object_id=account_id,
            safe_id=account.safe_id,
            details={"version": version},
        )
        await self._accounts.commit()
        return await self.get(account_id)

    async def set_fields(
        self,
        actor: Actor,
        account_id: uuid.UUID,
        template_id: uuid.UUID | None,
        values: dict[str, str | None],
    ) -> AccountDTO:
        account = await self._manageable(actor, account_id)
        template = await self._fields.template(template_id) if template_id else None
        changed = await self._fields.apply(actor, account, template, values)
        await self._audit.record(
            actor,
            "account.fields_update",
            object_type="account",
            object_id=account_id,
            safe_id=account.safe_id,
            details={"template": template.name if template else None, "changed": changed},
        )
        await self._accounts.commit()
        return await self.get(account_id)

    async def reveal_fields(self, account: AccountDTO) -> list[RevealedFieldDTO]:
        """The secret fields in clear. Only for a caller that may reveal the secret itself."""
        return await self._fields.reveal(account)

    async def delete(self, actor: Actor, account_id: uuid.UUID) -> None:
        account = await self._manageable(actor, account_id)
        await ensure_no_active_checkouts(self._accounts, [account_id])
        await self._vault.shred(ACCOUNT_SECRET, [account_id])
        await self._fields.shred([account_id])
        await self._accounts.delete(account_id)
        if account.target.personal:  # made for this entry alone
            await self._targets.delete(account.target_id)
        await self._audit.record(
            actor,
            "account.delete",
            object_type="account",
            object_id=account_id,
            safe_id=account.safe_id,
            details={
                "username": account.username,
                "target_id": str(account.target_id),
                "safe_id": str(account.safe_id),
            },
        )
        await self._accounts.commit()

    async def _check_reconcile(self, account: AccountDTO, reconcile_id: uuid.UUID) -> None:
        if reconcile_id == account.id:
            raise ConflictError("A credential cannot be its own reconcile account")
        other = await self._accounts.get(reconcile_id)
        if other is None or other.target_id != account.target_id:
            raise ConflictError("The reconcile account must be a credential on the same asset")
        if other.reconcile_account_id == account.id:
            raise ConflictError("Those two credentials would reconcile each other")
        key = other.secret_type == SecretType.SSH_KEY and other.target.platform == Platform.LINUX
        if other.secret_type != SecretType.PASSWORD and not key:
            raise ConflictError(
                "The reconcile account must have a password, or on Linux an SSH key"
            )

    async def _store_secret(self, actor: Actor, account: AccountDTO, value: str) -> int:
        """Store the next secret version. The caller holds the account row lock."""
        if account.secret_type == "password" and not value.strip():
            raise EmptySecretRefused("A password credential cannot store an empty password")
        if account.extra_lock:
            # Sealed for the lock's public key: storing needs no lock password.
            value = lock_text(account.extra_lock.public_key, value, str(account.id).encode())
        # Rotation keeps abandoned candidates as versions too: never reuse a number.
        version = await self._vault.next_version(ACCOUNT_SECRET, account.id)
        await self._vault.store(
            owner_type=ACCOUNT_SECRET,
            owner_id=account.id,
            version=version,
            plaintext=value,
            created_by=actor.id,
        )
        await self._accounts.update(
            account.id,
            {
                "secret_version": version,
                "secret_updated_at": utcnow(),
                "risk_flags": [f for f in account.risk_flags if f != HIGH_RISK_EMPTY_PASSWORD],
                "risk_checked_version": version,
                # A secret set by hand is unknown to the device until a verify; an
                # untrustworthy verify still needs its review (confirm or reconcile).
                "sync_status": account.sync_status
                if account.sync_status == "verify_untrustworthy"
                else "unknown",
            },
        )
        return version
