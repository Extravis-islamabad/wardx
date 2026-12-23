"""Event rule service providers, and the scheduler's entry point."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.context import Actor
from src.core.tenant import current_tenant
from src.dependencies.audit import build_audit_service
from src.dependencies.database import SQLSessionDep
from src.dependencies.reports import audit_readers
from src.dependencies.rotation import build_rotation_service
from src.dependencies.vault import build_vault_service
from src.repositories.audit.audit_event_repository import AuditEventRepository
from src.repositories.identity.user_repository import UserRepository
from src.repositories.notify.event_rule_repository import EventRuleRepository
from src.repositories.notify.notification_repository import NotificationRepository
from src.services.notify.event_rule_service import EventRuleService
from src.services.notify.event_task_service import EventTaskService
from src.services.notify.notification_service import NotificationService

_TASKS_PER_RUN = 50


def _actor_for(session: AsyncSession):
    async def actor_for(user_id: uuid.UUID) -> Actor | None:
        user = await UserRepository(session).get(user_id)
        return Actor.of(user) if user and user.is_active else None

    return actor_for


def build_event_rule_service(session: AsyncSession) -> EventRuleService:
    return EventRuleService(
        EventRuleRepository(session),
        AuditEventRepository(session),
        build_audit_service(session),
        build_vault_service(session),
        NotificationService(NotificationRepository(session)),
        _actor_for(session),
        audit_readers(session),
    )


def build_event_task_service(session: AsyncSession) -> EventTaskService:
    return EventTaskService(
        EventRuleRepository(session),
        build_audit_service(session),
        build_vault_service(session),
        NotificationService(NotificationRepository(session)),
        build_rotation_service(session),
        _actor_for(session),
    )


async def run_event_rules() -> int:
    """Read the current company's trail, then do what rules asked for."""
    sessions = current_tenant().session_factory()
    async with sessions() as session:
        found = await build_event_rule_service(session).read_trail()
    for _ in range(_TASKS_PER_RUN):
        async with sessions() as session:
            if not await build_event_task_service(session).run_next():
                break
    return found


async def get_event_rule_service(session: SQLSessionDep) -> EventRuleService:
    return build_event_rule_service(session)


async def get_event_task_service(session: SQLSessionDep) -> EventTaskService:
    return build_event_task_service(session)


EventRuleServiceDep = Annotated[EventRuleService, Depends(get_event_rule_service)]
EventTaskServiceDep = Annotated[EventTaskService, Depends(get_event_task_service)]
