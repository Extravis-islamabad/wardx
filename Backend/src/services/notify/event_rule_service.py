"""Event rules: who may keep them, and reading the audit trail for them.

Every audit event is seen once: finding the matches, telling people and queueing the rest
happen in the transaction that moves the cursor. Web calls and password changes follow from
the queue (event_task_service.py). A rule works with the rights of whoever saved it last.
"""

from __future__ import annotations

import contextlib
import uuid
from collections.abc import Awaitable, Callable
from fnmatch import fnmatchcase
from typing import Any

from src.contracts.dto.audit.audit_event_dto import AuditEventDTO
from src.contracts.dto.notify.event_rule_dto import CHANGE_PASSWORD, WEBHOOK, EventRuleDTO
from src.core.context import Actor
from src.core.permissions import AUDIT_VIEW, POLICY_MANAGE
from src.core.tenant import current_tenant
from src.errors.exceptions import AppError, NotFoundError
from src.models.base import utcnow
from src.repositories.audit.audit_event_repository import AuditEventRepository
from src.repositories.notify.event_rule_repository import EventRuleRepository
from src.services.audit.audit_service import AuditService
from src.services.notify.notification_service import NotificationService
from src.services.vault.vault_service import VaultService
from src.transport import webhook

WEBHOOK_SECRET = "event_webhook"
# A rule's own troubles never set off rules, or one rule could keep itself going.
TASK_FAILED = "event_rule.task_failed"
_BATCH = 500
_BATCHES_PER_RUN = 20
_EVENTS_PER_CALL = 100
_LINES = 5
# Changing a password writes these itself.
_FROM_CHANGES = ("rotation.", "secret.set")


class InvalidRule(AppError):
    status_code = 422
    code = "invalid_rule"


def may_keep_rules(actor: Actor) -> bool:
    return actor.can(POLICY_MANAGE) and actor.can(AUDIT_VIEW)


def matches(rule: EventRuleDTO, event: AuditEventDTO, folders: set[uuid.UUID]) -> bool:
    """``folders``: the event's folder and every folder above it."""

    def named(pattern: str) -> bool:
        # Opening pages is most of the trail; only a pattern that says so means it.
        return fnmatchcase(event.action, pattern) and (
            not event.action.endswith(".view") or pattern.endswith(".view")
        )

    return (
        rule.enabled
        and event.action != TASK_FAILED
        and rule.outcome in (None, event.outcome)
        and (rule.safe_id is None or rule.safe_id in folders)
        and any(named(p) for p in rule.actions)
    )


def describe(event: AuditEventDTO) -> str:
    what = f" ({event.object_name})" if event.object_name else ""
    failed = " failed" if event.outcome == "failure" else ""
    where = f" from {event.source_ip}" if event.source_ip else ""
    return f"{event.actor_name or 'system'}: {event.action}{what}{failed}{where}"


def call_body(rule: EventRuleDTO, events: list[AuditEventDTO]) -> dict[str, Any]:
    more = len(events) - _LINES
    lines = [describe(e) for e in events[:_LINES]] + ([f"and {more} more"] if more > 0 else [])
    return {
        "text": f"PAMX: {rule.name}\n" + "\n".join(lines),
        "rule": rule.name,
        "company": current_tenant().slug,
        "events": [
            {
                "seq": e.seq,
                "id": str(e.id),
                "time": e.occurred_at.isoformat(),
                "person": e.actor_name,
                "action": e.action,
                "outcome": e.outcome,
                "object_type": e.object_type,
                "object_id": str(e.object_id) if e.object_id else None,
                "object_name": e.object_name,
                "source_ip": e.source_ip,
            }
            for e in events
        ],
    }


class EventRuleService:
    def __init__(
        self,
        repo: EventRuleRepository,
        events: AuditEventRepository,
        audit: AuditService,
        vault: VaultService,
        notifications: NotificationService,
        actor_for: Callable[[uuid.UUID], Awaitable[Actor | None]],
        readers: Callable[[], Awaitable[dict[uuid.UUID, str]]],
    ) -> None:
        self._repo = repo
        self._events = events
        self._audit = audit
        self._vault = vault
        self._notifications = notifications
        self._actor_for = actor_for
        self._readers = readers

    # ── Keeping rules ──

    async def rules(self) -> list[EventRuleDTO]:
        return await self._repo.rules()

    async def get(self, rule_id: uuid.UUID) -> EventRuleDTO:
        rule = await self._repo.rule(rule_id)
        if rule is None:
            raise NotFoundError("Rule not found")
        return rule

    async def save(
        self, actor: Actor, rule_id: uuid.UUID | None, values: dict[str, Any]
    ) -> EventRuleDTO:
        """``webhook_url``: a new address, "" for none, None to leave it as it is."""
        current = await self.get(rule_id) if rule_id else None
        url = values.pop("webhook_url")
        values["actions"] = list(dict.fromkeys(values["actions"]))
        values["recipients"] = list(dict.fromkeys(values["recipients"]))
        if set(values["recipients"]) - (await self._readers()).keys():
            raise InvalidRule("Only people who may see the activity log can be told about events")
        if values["safe_id"] and values["safe_id"] not in await self._repo.parents():
            raise NotFoundError("Folder not found")
        if url == "":
            values["webhook_host"] = None
        elif url:
            try:
                values["webhook_host"] = webhook.parse(url).hostname
            except webhook.WebhookError as exc:
                raise InvalidRule(str(exc)) from exc
        calls = values.get("webhook_host", current and current.webhook_host)
        if not (values["recipients"] or calls or values["change_password"]):
            raise InvalidRule("Choose what the rule does")

        values |= {"owner_id": actor.id, "last_problem": None}
        saved = await self._repo.save(rule_id, values)
        if url is not None:  # an old address may hold a token: it does not stay behind
            await self._vault.shred(WEBHOOK_SECRET, [saved])
        if url:
            version = (current.webhook_version if current else 0) + 1
            await self._vault.store(
                owner_type=WEBHOOK_SECRET,
                owner_id=saved,
                version=version,
                plaintext=url,
                created_by=actor.id,
            )
            await self._repo.save(saved, {"webhook_version": version})
        rule = await self.get(saved)
        await self._record(
            actor,
            "event_rule.update" if rule_id else "event_rule.create",
            rule,
            actions=rule.actions,
            outcome=rule.outcome,
            folder=rule.safe_name,
            recipients=[str(r) for r in rule.recipients],
            webhook_host=rule.webhook_host,
            webhook_changed=bool(url),
            change_password=rule.change_password,
            enabled=rule.enabled,
        )
        return await self.get(saved)

    async def delete(self, actor: Actor, rule_id: uuid.UUID) -> None:
        rule = await self.get(rule_id)
        await self._vault.shred(WEBHOOK_SECRET, [rule_id])
        await self._repo.delete(rule_id)
        await self._record(actor, "event_rule.delete", rule)

    async def _record(self, actor: Actor, action: str, rule: EventRuleDTO, /, **details) -> None:
        await self._audit.record(
            actor,
            action,
            object_type="event_rule",
            object_id=rule.id,
            details={"name": rule.name, **details},
        )
        await self._repo.commit()

    # ── Reading the trail (the scheduler) ──

    async def read_trail(self) -> int:
        """Look at what was written since last time; returns how many matches rules had."""
        found = 0
        for _ in range(_BATCHES_PER_RUN):
            after = await self._repo.lock_cursor()
            if after is None:  # another node is reading
                await self._repo.rollback()
                return found
            events = await self._events.events_after(after, _BATCH)
            if events:
                found += await self._apply(events)
                await self._repo.move_cursor(events[-1].seq)
            await self._repo.commit()
            if len(events) < _BATCH:
                break
        return found

    async def _apply(self, events: list[AuditEventDTO]) -> int:
        rules = [r for r in await self._repo.rules() if r.enabled]
        if not rules:
            return 0
        parents = await self._repo.parents()
        above = {e.safe_id: self._above(e.safe_id, parents) for e in events}
        readers = await self._readers()
        found = 0
        for rule in rules:
            hits = [e for e in events if matches(rule, e, above[e.safe_id])]
            if not hits:
                continue
            found += len(hits)
            await self._repo.matched(rule.id, len(hits), utcnow())
            owner = await self._actor_for(rule.owner_id)
            if owner is None or not may_keep_rules(owner):
                await self._repo.note(
                    rule.id,
                    f"{rule.owner_name}, who saved this rule, may no longer keep rules. "
                    "Someone who may has to save it again.",
                )
                continue
            await self._act(rule, await self._events.named(hits), readers)
        return found

    @staticmethod
    def _above(
        folder: uuid.UUID | None, parents: dict[uuid.UUID, uuid.UUID | None]
    ) -> set[uuid.UUID]:
        out: set[uuid.UUID] = set()
        while folder and folder not in out:
            out.add(folder)
            folder = parents.get(folder)
        return out

    async def _act(
        self, rule: EventRuleDTO, hits: list[AuditEventDTO], readers: dict[uuid.UUID, str]
    ) -> None:
        told = set(rule.recipients) & readers.keys()
        if told:
            more = f"\nand {len(hits) - _LINES} more" if len(hits) > _LINES else ""
            await self._notifications.notify(
                told,
                kind="event_rule",
                title=rule.name if len(hits) == 1 else f"{rule.name}: {len(hits)} events",
                body="\n".join(describe(e) for e in hits[:_LINES]) + more,
                object_type="audit",
                object_id=rule.id,
            )
        if rule.webhook_host:
            for start in range(0, len(hits), _EVENTS_PER_CALL):
                body = call_body(rule, hits[start : start + _EVENTS_PER_CALL])
                await self._repo.add_task(rule.id, WEBHOOK, body)
        if rule.change_password:
            accounts: dict[uuid.UUID, AuditEventDTO] = {}
            for event in hits:
                if event.action.startswith(_FROM_CHANGES) or event.outcome != "success":
                    continue
                account = await self._account(event)
                if account:
                    accounts.setdefault(account, event)
            for account, event in accounts.items():
                payload = {"account_id": str(account), "event": describe(event), "seq": event.seq}
                await self._repo.add_task(rule.id, CHANGE_PASSWORD, payload)

    async def _account(self, event: AuditEventDTO) -> uuid.UUID | None:
        # One odd event must not hold up the trail for good.
        with contextlib.suppress(ValueError):
            if event.details.get("account_id"):
                return uuid.UUID(str(event.details["account_id"]))
        if event.object_type and event.object_id:
            return await self._events.account_of(event.object_type, event.object_id)
        return None
