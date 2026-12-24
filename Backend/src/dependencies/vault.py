"""Vault service provider."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.tenant import current_tenant
from src.dependencies.database import SQLSessionDep
from src.dependencies.keys import build_tenant_key_service
from src.keys.runtime import key_provider
from src.repositories.vault.secret_repository import SecretRepository
from src.services.keys.tenant_vault_keys import TenantVaultKeys
from src.services.vault.vault_service import VaultService


def build_vault_keys(session: AsyncSession) -> TenantVaultKeys:
    tenant = current_tenant()
    return TenantVaultKeys(
        build_tenant_key_service(session, tenant),
        tenant.tenant_id,
        before=key_provider() if tenant.is_default else None,
    )


def build_vault_service(session: AsyncSession) -> VaultService:
    return VaultService(SecretRepository(session), build_vault_keys(session))


async def get_vault_service(session: SQLSessionDep) -> VaultService:
    return build_vault_service(session)


VaultServiceDep = Annotated[VaultService, Depends(get_vault_service)]
