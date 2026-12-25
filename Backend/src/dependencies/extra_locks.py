"""Extra lock providers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.dependencies.audit import build_audit_service
from src.dependencies.database import SQLSessionDep
from src.dependencies.inventory import build_account_service
from src.dependencies.vault import build_vault_service
from src.repositories.inventory.account_file_repository import AccountFileRepository
from src.repositories.inventory.account_repository import AccountRepository
from src.repositories.vault.extra_lock_repository import ExtraLockRepository
from src.services.vault.extra_lock_service import ExtraLockService


def build_extra_lock_service(session: AsyncSession) -> ExtraLockService:
    return ExtraLockService(
        ExtraLockRepository(session),
        build_account_service(session),
        AccountRepository(session),
        AccountFileRepository(session),
        build_vault_service(session),
        build_audit_service(session),
    )


async def get_extra_lock_service(session: SQLSessionDep) -> ExtraLockService:
    return build_extra_lock_service(session)


ExtraLockServiceDep = Annotated[ExtraLockService, Depends(get_extra_lock_service)]
