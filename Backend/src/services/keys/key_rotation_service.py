"""New versions of a company's keys, and moving what is under older ones (TENANCY_KEYS.md §6).

- ``rotate`` starts a new version: used for everything from then on. Older versions stay, as
  recordings, audit events and backups made with them still need them.
- ``rewrap`` puts the data keys of the vault's secrets under the current vault key. Also how the
  main company's secrets leave the master key, which wrapped them before there were companies.
- ``rewrap_master`` puts every company's keys under the current master key after
  it was replaced, or moved into an HSM (the old one stays configured until then).

Each step leaves everything readable, so a run may stop anywhere; the next one goes on. This is
housekeeping, not an answer to a leaked key: secrets themselves are not encrypted again.
"""

from __future__ import annotations

import uuid

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.contracts.dto.keys.tenant_key_dto import KeyStatusDTO, MasterKeyDTO
from src.core import fips
from src.core.context import SYSTEM_ACTOR, Actor
from src.core.enums import KeyPurpose
from src.core.tenant import TenantContext
from src.errors.exceptions import ConflictError, VaultError
from src.keys.hsm_provider import PREFIX
from src.keys.provider import KeyIntegrityError, KeyProvider, KeyProviderError, WrappedKey
from src.repositories.keys.tenant_key_repository import TenantKeyRepository
from src.repositories.vault.secret_repository import SecretRepository
from src.services.audit.audit_service import AuditService
from src.services.keys.tenant_key_service import TenantKeyService, key_aad
from src.services.keys.tenant_vault_keys import TenantVaultKeys, vault_key_id
from src.vault.envelope import VaultIntegrityError, rewrap, secret_aad

logger = structlog.get_logger(__name__)

# The ones PAMX uses today.
ROTATABLE = (KeyPurpose.VAULT, KeyPurpose.FILES, KeyPurpose.AUDIT)
_BATCH = 200


class KeyRotationService:
    def __init__(
        self,
        tenant: TenantContext,
        main: async_sessionmaker[AsyncSession],
        provider: KeyProvider,
        keys: TenantKeyService,
        vault_keys: TenantVaultKeys,
        secrets: SecretRepository,
        audit: AuditService,
    ) -> None:
        self._tenant = tenant
        self._main = main
        self._provider = provider
        self._tenant_keys = keys
        self._vault_keys = vault_keys
        self._secrets = secrets
        self._audit = audit

    async def status(self) -> list[KeyStatusDTO]:
        async with self._main() as main:
            rows = await TenantKeyRepository(main).of_tenant(self._tenant.tenant_id)
        out = []
        for purpose in ROTATABLE:
            mine = [r for r in rows if r.purpose == purpose]
            active = next((r for r in mine if r.state == "active"), None)
            waiting = 0
            if purpose is KeyPurpose.VAULT:
                current = vault_key_id(active.version) if active else ""
                waiting = await self._secrets.count_not_under(current)
            out.append(
                KeyStatusDTO(
                    purpose=purpose,
                    version=active.version if active else None,
                    created_at=active.created_at if active else None,
                    older_versions=len(mine) - bool(active),
                    waiting=waiting,
                    master_waiting=sum(
                        r.wrapped_key is not None and r.kek_id != self._provider.active_key_id
                        for r in mine
                    ),
                )
            )
        return out

    async def master(self) -> MasterKeyDTO:
        try:
            await self._provider.health()
            problem = None
        except KeyProviderError as exc:
            problem = str(exc)
        return MasterKeyDTO(
            self._provider.active_key_id.startswith(PREFIX), problem, fips=fips.enabled()
        )

    async def rotate(self, actor: Actor, purpose: KeyPurpose) -> None:
        tenant_id = self._tenant.tenant_id
        await self._tenant_keys.active(purpose)  # makes version 1 if there is none yet
        # The keys are in the main database, the audit trail in the company's: the new version
        # is committed only once its event is written, and undone when that fails.
        async with self._main() as main:
            repo = TenantKeyRepository(main)
            old = await repo.retire_active(tenant_id, purpose)
            if old is None:
                raise ConflictError("Someone else just started a new version of this key")
            try:
                _, wrapped = await self._provider.generate(key_aad(tenant_id, purpose, old + 1))
            except KeyProviderError as exc:
                raise VaultError(f"The {purpose} key cannot be made: {exc}") from exc
            await repo.add_active(tenant_id, purpose, old + 1, wrapped)
            await self._audit.record(
                actor,
                "keys.rotate",
                object_type="key",
                details={"purpose": purpose.value, "from_version": old, "to_version": old + 1},
            )
            await main.commit()
        await self._secrets.commit()

    async def rewrap(self) -> tuple[int, int]:
        """(moved, failed). A secret that does not open stays as it is, and is tried again."""
        moved = failed = 0
        after = uuid.UUID(int=0)
        version, _ = await self._tenant_keys.active(KeyPurpose.VAULT)
        while True:
            rows = await self._secrets.lock_not_under(
                vault_key_id(version), after=after, limit=_BATCH
            )
            if not rows:
                break
            for secret_id, owner_type, owner_id, number, sealed in rows:
                try:
                    fresh = await rewrap(
                        self._vault_keys, sealed, secret_aad(owner_type, owner_id, number)
                    )
                except (KeyProviderError, VaultIntegrityError) as exc:
                    failed += 1
                    logger.warning("rewrap_failed", secret=str(secret_id), error=str(exc))
                    continue
                await self._secrets.set_data_key(secret_id, fresh)
                moved += 1
            after = rows[-1][0]
            await self._secrets.commit()
        if moved:
            await self._audit.record_alone(
                SYSTEM_ACTOR,
                "keys.rewrap",
                object_type="key",
                details={"purpose": "vault", "version": version, "moved": moved, "failed": failed},
            )
        else:
            await self._secrets.rollback()
        return moved, failed

    async def rewrap_master(self) -> tuple[int, int]:
        """Every company's keys, so only for the main company's run."""
        moved = failed = 0
        async with self._main() as main:
            repo = TenantKeyRepository(main)
            for row in await repo.lock_not_under(self._provider.active_key_id):
                aad = key_aad(row.tenant_id, row.purpose, row.version)
                try:
                    key = await self._provider.unwrap(
                        WrappedKey(row.kek_id, row.wrap_nonce or b"", row.wrapped_key or b""), aad
                    )
                    fresh = await self._provider.wrap(key, aad)
                    if await self._provider.unwrap(fresh, aad) != key:
                        raise KeyIntegrityError("the new wrap does not open")
                except (KeyProviderError, KeyIntegrityError) as exc:
                    failed += 1
                    logger.warning("master_rewrap_failed", key=str(row.id), error=str(exc))
                    continue
                await repo.set_wrap(row.id, fresh)
                moved += 1
            await main.commit()
        if moved:
            await self._audit.record_alone(
                SYSTEM_ACTOR,
                "keys.master_rewrap",
                object_type="key",
                details={
                    "master_key": self._provider.active_key_id,
                    "moved": moved,
                    "failed": failed,
                },
            )
        return moved, failed
