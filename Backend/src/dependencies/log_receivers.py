"""Log server providers, and the scheduler's entry point."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.tenant import current_tenant
from src.dependencies.audit import build_audit_service
from src.dependencies.database import SQLSessionDep
from src.repositories.audit.audit_event_repository import AuditEventRepository
from src.repositories.notify.log_receiver_repository import LogReceiverRepository
from src.repositories.notify.notification_repository import NotificationRepository
from src.services.notify.log_receiver_service import LogReceiverService
from src.services.notify.notification_service import NotificationService


def build_log_receiver_service(session: AsyncSession) -> LogReceiverService:
    return LogReceiverService(
        LogReceiverRepository(session),
        AuditEventRepository(session),
        build_audit_service(session),
        NotificationService(NotificationRepository(session)),
    )


async def send_audit_trail() -> int:
    """Bring the current company's log servers up to date, each once; returns how many."""
    sessions = current_tenant().session_factory()
    async with sessions() as session:
        receivers = await build_log_receiver_service(session).receivers()
    done = 0
    for _ in receivers:
        async with sessions() as session:
            if not await build_log_receiver_service(session).send_next():
                break
        done += 1
    return done


async def get_log_receiver_service(session: SQLSessionDep) -> LogReceiverService:
    return build_log_receiver_service(session)


LogReceiverServiceDep = Annotated[LogReceiverService, Depends(get_log_receiver_service)]
