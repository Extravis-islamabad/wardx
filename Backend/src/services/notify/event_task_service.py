"""What event rules do outside the database: web calls and password changes.

A web call that fails is tried again for about a day. A password change is asked for once: the
rotation engine has retries of its own, and a refusal does not go away by itself. What failed
for good is on the rule, on the audit trail and in its owner's notifications.
"""

from __future__ import annotations

import json
import uuid
from datetime import timedelta

import structlog

from src.contracts.dto.notify.event_rule_dto import WEBHOOK, EventRuleDTO, EventTaskDTO
from src.core.context import SYSTEM_ACTOR
from src.errors.exceptions import AppError
from src.models.base import utcnow
from src.repositories.notify.event_rule_repository import EventRuleRepository
from src.services.audit.audit_service import AuditService
from src.services.notify.event_rule_service import (
    TASK_FAILED,
    WEBHOOK_SECRET,
    InvalidRule,
    may_keep_rules,
)
from src.services.notify.notification_service import NotificationService
from src.services.rotation.rotation_service import RotationService
from src.services.vault.vault_service import VaultService
from src.transport import webhook

logger = structlog.get_logger(__name__)

_HOLD = timedelta(minutes=5)
# How long to wait after each failed web call.
_WAITS = [timedelta(minutes=m) for m in (1, 5, 30, 120, 480, 960)]


class EventTaskService:
    def __init__(
        self,
        repo: EventRuleRepository,
        audit: AuditService,
        vault: VaultService,
        notifications: NotificationService,
        rotation: RotationService,
        actor_for,
    ) -> None:
        self._repo = repo
        self._audit = audit
        self._vault = vault
        self._notifications = notifications
        self._rotation = rotation
        self._actor_for = actor_for

    async def run_next(self) -> bool:
        """Do one task that is due; False when there is none."""
        task = await self._repo.take_task(utcnow(), _HOLD)
        await self._repo.commit()
        if task is None:
            return False
        rule = await self._repo.rule(task.rule_id)
        if rule is None:
            return True
        again = False
        try:
            if task.kind == WEBHOOK:
                await self._call(rule, task.payload)
            else:
                await self._change_password(rule, task)
        except webhook.WebhookError as exc:
            problem, again = str(exc), task.attempts <= len(_WAITS)
        except AppError as exc:
            problem = f"{exc.message} ({task.payload.get('event', rule.name)})"
        except Exception as exc:
            logger.exception("event_task_failed", rule=rule.name, kind=task.kind)
            problem = f"It stopped unexpectedly ({type(exc).__name__})"
        else:
            problem = None
        # Whatever failed may have left a broken transaction behind.
        await self._repo.rollback()
        await self._repo.note(rule.id, problem)
        if again:
            await self._repo.retry_task(task.id, utcnow() + _WAITS[task.attempts - 1])
        else:
            await self._repo.drop_task(task.id)
            if problem:
                await self._give_up(rule, task.kind, problem)
        await self._repo.commit()
        return True

    async def try_webhook(self, rule: EventRuleDTO) -> str | None:
        """Send a test call; what went wrong, or None."""
        if not rule.webhook_host:
            raise InvalidRule("This rule calls no web address")
        text = f"PAMX: {rule.name}\nThis is a test."
        try:
            await self._call(rule, {"text": text, "rule": rule.name, "test": True, "events": []})
        except webhook.WebhookError as exc:
            return str(exc)
        return None

    async def _call(self, rule: EventRuleDTO, body: dict) -> None:
        if not rule.webhook_host:  # taken off the rule since
            return
        url = await self._vault.read(
            owner_type=WEBHOOK_SECRET, owner_id=rule.id, version=rule.webhook_version
        )
        await self._repo.rollback()  # no transaction stays open while the other side answers
        await webhook.post(url, json.dumps(body, ensure_ascii=False).encode())

    async def _change_password(self, rule: EventRuleDTO, task: EventTaskDTO) -> None:
        owner = await self._actor_for(rule.owner_id)
        if owner is None or not may_keep_rules(owner):
            raise InvalidRule(f"{rule.owner_name} may no longer keep rules")
        await self._rotation.request(
            owner,
            uuid.UUID(task.payload["account_id"]),
            "rotate",
            f"Event rule {rule.name}: {task.payload['event']}"[:500],
        )

    async def _give_up(self, rule: EventRuleDTO, kind: str, problem: str) -> None:
        await self._notifications.notify(
            [rule.owner_id],
            kind="event_rule",
            title=f"Event rule {rule.name} did not work",
            body=problem,
            object_type="event_rule",
            object_id=rule.id,
        )
        await self._audit.record(
            SYSTEM_ACTOR,
            TASK_FAILED,
            object_type="event_rule",
            object_id=rule.id,
            outcome="failure",
            details={"name": rule.name, "what": kind, "problem": problem},
        )
