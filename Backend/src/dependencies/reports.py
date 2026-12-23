"""Report service providers, and the scheduler's entry point."""

from __future__ import annotations

import uuid
from typing import Annotated

import structlog
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.context import Actor
from src.core.permissions import AUDIT_VIEW
from src.core.tenant import current_tenant
from src.dependencies.audit import build_audit_service
from src.dependencies.database import SQLSessionDep
from src.repositories.audit.audit_event_repository import AuditEventRepository
from src.repositories.identity.user_repository import UserRepository
from src.repositories.notify.notification_repository import NotificationRepository
from src.repositories.reports.report_repository import ReportRepository
from src.services.notify.notification_service import NotificationService
from src.services.reports.report_builder import ReportBuilder
from src.services.reports.report_service import ReportService

logger = structlog.get_logger(__name__)


def build_report_service(session: AsyncSession) -> ReportService:
    async def readers() -> dict[uuid.UUID, str]:
        return {
            user.id: user.full_name or user.username
            for user in await UserRepository(session).active()
            # Direct grants are for break-glass only, so the role decides.
            if Actor.of(user).can(AUDIT_VIEW)
        }

    repo = ReportRepository(session)
    return ReportService(
        repo,
        ReportBuilder(repo, AuditEventRepository(session)),
        build_audit_service(session),
        NotificationService(NotificationRepository(session)),
        readers,
    )


async def run_due_reports() -> int:
    """Make every report of the current company that is due, one after another."""
    sessions = current_tenant().session_factory()
    async with sessions() as session:
        due = await build_report_service(session).due()
    for schedule_id in due:
        async with sessions() as session:
            try:
                await build_report_service(session).run(schedule_id)
            except Exception:
                logger.exception("report_run_failed", schedule=str(schedule_id))
    return len(due)


async def get_report_service(session: SQLSessionDep) -> ReportService:
    return build_report_service(session)


ReportServiceDep = Annotated[ReportService, Depends(get_report_service)]
