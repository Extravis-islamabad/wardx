"""Company (tenant) administration providers, and preparing companies at startup."""

from __future__ import annotations

from typing import Annotated

import structlog
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import get_settings
from src.core.security import hash_password
from src.core.tenant import TenantContext, tenant_scope
from src.core.tenant_database import create_database, migrate_database
from src.dependencies.audit import build_audit_service
from src.dependencies.database import SQLSessionDep
from src.dependencies.identity import build_user_service
from src.errors.exceptions import ConflictError
from src.repositories.identity.user_repository import UserRepository
from src.repositories.platform.tenant_repository import TenantRepository
from src.services.platform.tenant_registry import registry
from src.services.platform.tenant_service import TenantService

logger = structlog.get_logger(__name__)


async def provision(tenant: TenantContext, admin_username: str, admin_password: str) -> None:
    await create_database(tenant.database)
    await migrate_database(tenant.database)
    settings = get_settings().model_copy(
        update={
            "bootstrap_admin_username": admin_username,
            "bootstrap_admin_password": admin_password,
        }
    )
    with tenant_scope(tenant):
        async with tenant.session_factory()() as session:
            users = UserRepository(session)
            if await users.count() == 0:
                await build_user_service(session).bootstrap_admin(settings)
                return
            # An earlier attempt got this far and nobody has signed in since: the company was
            # never active. The password given now is the one that counts.
            admin = await users.find_by_username(admin_username)
            if admin is None:
                raise ConflictError("Its first administrator exists already under another name")
            await users.update(admin.id, {"password_hash": await hash_password(admin_password)})
            await users.commit()


async def prepare_tenants() -> None:
    """At startup: every company's database gets the pending migrations. One that fails is
    left out on this node, so it cannot run on an old schema or stop the others."""
    for tenant in await registry.active():
        if tenant.database_name is None:
            continue
        try:
            await migrate_database(tenant.database_name)
        except Exception:
            registry.block(tenant.id)
            logger.exception("tenant_unavailable", code=tenant.code)
        else:
            registry.unblock(tenant.id)


def build_tenant_service(session: AsyncSession) -> TenantService:
    """On a main-database session: only the default company's administrators get here."""
    return TenantService(
        TenantRepository(session), build_audit_service(session), registry, provision
    )


async def get_tenant_service(session: SQLSessionDep) -> TenantService:
    return build_tenant_service(session)


TenantServiceDep = Annotated[TenantService, Depends(get_tenant_service)]
