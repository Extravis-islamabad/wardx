"""Mail providers, and the scheduler's entry point."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.tenant import current_tenant
from src.dependencies.audit import build_audit_service
from src.dependencies.database import SQLSessionDep
from src.dependencies.vault import build_vault_service
from src.repositories.identity.user_repository import UserRepository
from src.repositories.notify.mail_repository import MailRepository
from src.services.notify.mail_service import MailService

_PEOPLE_PER_RUN = 100


def build_mail_service(session: AsyncSession) -> MailService:
    return MailService(
        MailRepository(session),
        UserRepository(session),
        build_vault_service(session),
        build_audit_service(session),
    )


async def send_mail() -> int:
    """Mail what the current company's people are to be told; returns to how many."""
    sessions = current_tenant().session_factory()
    for done in range(_PEOPLE_PER_RUN):
        async with sessions() as session:
            if not await build_mail_service(session).send_next():
                return done
    return _PEOPLE_PER_RUN


async def get_mail_service(session: SQLSessionDep) -> MailService:
    return build_mail_service(session)


MailServiceDep = Annotated[MailService, Depends(get_mail_service)]
