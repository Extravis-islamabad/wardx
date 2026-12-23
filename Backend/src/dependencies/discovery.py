"""Discovery service providers, and the scheduler's entry point."""

from __future__ import annotations

import asyncio
import uuid
from typing import Annotated

import structlog
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import Settings, get_settings
from src.core.context import Actor
from src.core.tenant import current_tenant
from src.dependencies.audit import build_audit_service
from src.dependencies.database import SQLSessionDep
from src.dependencies.identity import build_user_grant_service
from src.dependencies.inventory import build_account_service, build_target_service
from src.dependencies.safes import build_safe_access_service
from src.dependencies.vault import build_vault_service
from src.repositories.discovery.discovery_repository import DiscoveryRepository
from src.repositories.identity.user_repository import UserRepository
from src.repositories.rotation.rotation_account_repository import RotationAccountRepository
from src.rotation.drivers.registry import default_registry
from src.services.discovery.discovery_service import DiscoveryService

logger = structlog.get_logger(__name__)

_SCANS_AT_ONCE = 3


def build_discovery_service(
    session: AsyncSession, settings: Settings | None = None
) -> DiscoveryService:
    settings = settings or get_settings()

    async def actor_for(user_id: uuid.UUID) -> Actor | None:
        user = await UserRepository(session).get(user_id)
        if user is None or not user.is_active:
            return None
        grants = await build_user_grant_service(session).codenames(user_id)
        return Actor.of(user, grants=grants)

    return DiscoveryService(
        DiscoveryRepository(session),
        RotationAccountRepository(session),
        build_target_service(session),
        build_account_service(session),
        build_safe_access_service(session),
        build_vault_service(session),
        build_audit_service(session),
        default_registry(),
        actor_for,
        connect_timeout=settings.rotation_connect_timeout_seconds,
        command_timeout=settings.rotation_command_timeout_seconds,
    )


async def run_due_discovery(settings: Settings | None = None) -> int:
    """Run every source of the current company that is due."""
    sessions = current_tenant().session_factory()
    async with sessions() as session:
        due = await build_discovery_service(session, settings).due()
    slots = asyncio.Semaphore(_SCANS_AT_ONCE)

    async def one(source_id: uuid.UUID) -> None:
        async with slots, sessions() as session:
            try:
                await build_discovery_service(session, settings).run(source_id)
            except Exception:
                logger.exception("discovery_run_failed", source=str(source_id))

    await asyncio.gather(*(one(s) for s in due))
    return len(due)


async def get_discovery_service(session: SQLSessionDep) -> DiscoveryService:
    return build_discovery_service(session)


DiscoveryServiceDep = Annotated[DiscoveryService, Depends(get_discovery_service)]
