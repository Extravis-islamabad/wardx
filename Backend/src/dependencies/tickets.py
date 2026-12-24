"""Ticket system providers, and the scheduler's entry point."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.tenant import current_tenant
from src.dependencies.audit import build_audit_service
from src.dependencies.database import SQLSessionDep
from src.dependencies.vault import build_vault_service
from src.repositories.access.ticket_system_repository import TicketSystemRepository
from src.repositories.identity.user_repository import UserRepository
from src.services.access.ticket_system_service import TicketSystemService

_NOTES_PER_RUN = 50


def build_ticket_system_service(session: AsyncSession) -> TicketSystemService:
    async def email_of(user_id: uuid.UUID) -> str | None:
        user = await UserRepository(session).get(user_id)
        return user.email if user else None

    return TicketSystemService(
        TicketSystemRepository(session),
        build_vault_service(session),
        build_audit_service(session),
        email_of,
    )


async def write_ticket_notes() -> int:
    """Write what is due on the current company's tickets."""
    sessions = current_tenant().session_factory()
    for done in range(_NOTES_PER_RUN):
        async with sessions() as session:
            if not await build_ticket_system_service(session).write_next():
                return done
    return _NOTES_PER_RUN


async def get_ticket_system_service(session: SQLSessionDep) -> TicketSystemService:
    return build_ticket_system_service(session)


TicketSystemServiceDep = Annotated[TicketSystemService, Depends(get_ticket_system_service)]
