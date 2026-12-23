"""Tenant key service provider."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import session_factory
from src.core.tenant import TenantContext, current_tenant
from src.keys.runtime import key_provider
from src.repositories.keys.tenant_key_repository import ParentKeyRepository, TenantKeyRepository
from src.services.keys.tenant_key_service import TenantKeyService


def build_tenant_key_service(
    session: AsyncSession, tenant: TenantContext | None = None
) -> TenantKeyService:
    tenant = tenant or current_tenant()
    repo = (
        TenantKeyRepository(session)
        if tenant.is_default
        else ParentKeyRepository(session_factory())
    )
    return TenantKeyService(repo, key_provider(), tenant)
