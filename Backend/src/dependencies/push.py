"""Push providers, and the scheduler's entry point."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.tenant import current_tenant
from src.dependencies.audit import build_audit_service
from src.dependencies.database import SQLSessionDep
from src.dependencies.vault import build_vault_service
from src.repositories.notify.push_repository import PushRepository
from src.services.notify.push_service import PushService

_PER_RUN = 100


def build_push_service(session: AsyncSession) -> PushService:
    return PushService(
        PushRepository(session), build_vault_service(session), build_audit_service(session)
    )


async def send_pushes() -> int:
    """Send the current company's notifications to people's devices; returns how many."""
    sessions = current_tenant().session_factory()
    for done in range(_PER_RUN):
        async with sessions() as session:
            if not await build_push_service(session).send_next():
                return done
    return _PER_RUN


async def get_push_service(session: SQLSessionDep) -> PushService:
    return build_push_service(session)


PushServiceDep = Annotated[PushService, Depends(get_push_service)]
