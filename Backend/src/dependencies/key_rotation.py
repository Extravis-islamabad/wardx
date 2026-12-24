"""Key rotation: its service, and the job that moves what is under older keys."""

from __future__ import annotations

from typing import Annotated

import structlog
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.db import session_factory
from src.core.tenant import current_tenant
from src.dependencies.audit import build_audit_service
from src.dependencies.database import SQLSessionDep
from src.dependencies.keys import build_tenant_key_service
from src.dependencies.vault import build_vault_keys
from src.keys.runtime import key_provider
from src.repositories.vault.secret_repository import SecretRepository
from src.services.keys.key_rotation_service import KeyRotationService

logger = structlog.get_logger(__name__)


def build_key_rotation_service(session: AsyncSession) -> KeyRotationService:
    return KeyRotationService(
        current_tenant(),
        session_factory(),
        key_provider(),
        build_tenant_key_service(session),
        build_vault_keys(session),
        SecretRepository(session),
        build_audit_service(session),
    )


async def rewrap_keys() -> None:
    """In each company: its secrets under its current key. In the main one, also every
    company's keys under the current master key."""
    async with current_tenant().session_factory()() as session:
        service = build_key_rotation_service(session)
        master = await service.rewrap_master() if current_tenant().is_default else (0, 0)
        secrets = await service.rewrap()
    if any(master) or any(secrets):
        logger.info("keys_rewrapped", keys=master, secrets=secrets)


async def get_key_rotation_service(session: SQLSessionDep) -> KeyRotationService:
    return build_key_rotation_service(session)


KeyRotationServiceDep = Annotated[KeyRotationService, Depends(get_key_rotation_service)]
