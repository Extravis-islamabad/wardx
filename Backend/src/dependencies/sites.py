"""Site service providers, and the scheduler's entry point."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import Settings, get_settings
from src.core.tenant import current_tenant
from src.dependencies.audit import build_audit_service
from src.dependencies.database import SQLSessionDep
from src.dependencies.identity import build_alert_service
from src.repositories.inventory.site_repository import SiteRepository
from src.services.inventory.site_service import SiteService


def build_site_service(session: AsyncSession, settings: Settings | None = None) -> SiteService:
    return SiteService(
        SiteRepository(session),
        build_audit_service(session),
        build_alert_service(session),
        settings or get_settings(),
    )


async def watch_sites() -> int:
    async with current_tenant().session_factory()() as session:
        return await build_site_service(session).watch()


async def get_site_service(session: SQLSessionDep) -> SiteService:
    return build_site_service(session)


SiteServiceDep = Annotated[SiteService, Depends(get_site_service)]


async def get_gateway_host_key(session: SQLSessionDep) -> str | None:
    return await SiteRepository(session).gateway_key()


GatewayHostKeyDep = Annotated[str | None, Depends(get_gateway_host_key)]
