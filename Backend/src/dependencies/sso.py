"""Single sign-on providers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import get_settings
from src.dependencies.audit import build_audit_service
from src.dependencies.database import SQLSessionDep
from src.dependencies.identity import build_auth_service, signed_in_actor
from src.dependencies.vault import build_vault_service
from src.repositories.identity.group_cache_repository import GroupCacheRepository
from src.repositories.identity.role_repository import RoleRepository
from src.repositories.identity.sso_repository import SsoRepository
from src.repositories.identity.user_repository import UserRepository
from src.services.identity.gateway_password_service import GatewayPasswordService
from src.services.identity.sso_provider_service import SsoProviderService
from src.services.identity.sso_service import SsoService


def build_sso_provider_service(session: AsyncSession) -> SsoProviderService:
    return SsoProviderService(
        SsoRepository(session),
        RoleRepository(session),
        build_vault_service(session),
        build_audit_service(session),
    )


def build_gateway_password_service(session: AsyncSession) -> GatewayPasswordService:
    return GatewayPasswordService(
        SsoRepository(session),
        build_audit_service(session),
        lambda user_id, source_ip: signed_in_actor(session, user_id, source_ip),
        get_settings().trusted_proxies,
    )


async def get_sso_provider_service(session: SQLSessionDep) -> SsoProviderService:
    return build_sso_provider_service(session)


async def get_sso_service(session: SQLSessionDep) -> SsoService:
    return SsoService(
        SsoRepository(session),
        build_sso_provider_service(session),
        UserRepository(session),
        GroupCacheRepository(session),
        build_auth_service(session),
        build_audit_service(session),
    )


async def get_gateway_password_service(session: SQLSessionDep) -> GatewayPasswordService:
    return build_gateway_password_service(session)


SsoProviderServiceDep = Annotated[SsoProviderService, Depends(get_sso_provider_service)]
SsoServiceDep = Annotated[SsoService, Depends(get_sso_service)]
GatewayPasswordServiceDep = Annotated[GatewayPasswordService, Depends(get_gateway_password_service)]
