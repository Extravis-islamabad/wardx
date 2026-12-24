"""Sending the audit trail to a SIEM or log server as it grows.

Each receiver has its own place in the trail and moves on only after a lot was sent, so nothing
is left out while one is away; a lot that broke off is sent again whole, with the same ``seq``.
"""

from __future__ import annotations

import socket
import uuid
from datetime import timedelta
from typing import Any

import structlog

from src.contracts.dto.audit.audit_event_dto import AuditEventDTO
from src.contracts.dto.notify.log_receiver_dto import LogReceiverDTO
from src.core.context import SYSTEM_ACTOR, Actor
from src.core.tenant import current_tenant
from src.errors.exceptions import AppError, NotFoundError
from src.models.base import utcnow
from src.repositories.audit.audit_event_repository import AuditEventRepository
from src.repositories.notify.log_receiver_repository import LogReceiverRepository
from src.services.audit.audit_service import AuditService
from src.services.notify.notification_service import NotificationService
from src.transport.syslog import formats, sender

logger = structlog.get_logger(__name__)

_LOT = 500
_LOTS_PER_RUN = 20
_HOLD = timedelta(minutes=3)
_AGAIN = timedelta(minutes=1)
# A restart of the log server is nobody's business.
_TELL_AFTER = timedelta(minutes=15)


class InvalidReceiver(AppError):
    status_code = 422
    code = "invalid_log_receiver"


class LogReceiverService:
    def __init__(
        self,
        repo: LogReceiverRepository,
        events: AuditEventRepository,
        audit: AuditService,
        notifications: NotificationService,
    ) -> None:
        self._repo = repo
        self._events = events
        self._audit = audit
        self._notifications = notifications

    async def receivers(self) -> list[LogReceiverDTO]:
        return await self._repo.all()

    async def get(self, receiver_id: uuid.UUID) -> LogReceiverDTO:
        found = await self._repo.all(receiver_id)
        if not found:
            raise NotFoundError("Log server not found")
        return found[0]

    async def save(
        self, actor: Actor, receiver_id: uuid.UUID | None, values: dict[str, Any]
    ) -> LogReceiverDTO:
        """``from_start``: send the whole trail (again), not only what happens from now on."""
        if receiver_id:
            await self.get(receiver_id)
        from_start = values.pop("from_start")
        if values["transport"] != "tls":
            values["ca_pem"] = None
        try:
            sender.tls_context(values["ca_pem"])
        except sender.SyslogError as exc:
            raise InvalidReceiver(str(exc)) from exc
        if from_start:
            values["after_seq"] = 0
        elif receiver_id is None:
            values["after_seq"] = await self._repo.last_seq()
        afresh = {"last_problem": None, "failing_since": None, "told": False, "next_at": utcnow()}
        saved = await self._repo.save(receiver_id, {**values, **afresh, "owner_id": actor.id})
        receiver = await self.get(saved)
        await self._record(
            actor,
            "log_receiver.update" if receiver_id else "log_receiver.create",
            receiver,
            host=receiver.host,
            port=receiver.port,
            transport=receiver.transport,
            format=receiver.format,
            enabled=receiver.enabled,
            with_views=receiver.with_views,
            from_start=from_start,
        )
        await self._repo.commit()
        return await self.get(saved)

    async def delete(self, actor: Actor, receiver_id: uuid.UUID) -> None:
        receiver = await self.get(receiver_id)
        await self._repo.delete(receiver_id)
        await self._record(actor, "log_receiver.delete", receiver, host=receiver.host)
        await self._repo.commit()

    async def test(self, actor: Actor, receiver_id: uuid.UUID) -> str | None:
        """Send one event about this test; what went wrong, or None."""
        receiver = await self.get(receiver_id)
        event = await self._record(actor, "log_receiver.test", receiver, host=receiver.host)
        await self._repo.commit()
        try:
            await self._send(receiver, [event])
        except sender.SyslogError as exc:
            return str(exc)
        return None

    # ── Sending (the scheduler) ──

    async def send_next(self) -> bool:
        """Bring one receiver that is due up to date; False when none is."""
        receiver = await self._repo.take(utcnow(), _HOLD)
        await self._repo.commit()
        if receiver is None:
            return False
        after, problem, sent = receiver.after_seq, None, False
        try:
            for _ in range(_LOTS_PER_RUN):
                events = await self._events.events_after(after, _LOT)
                if not events:
                    break
                wanted = [
                    e for e in events if receiver.with_views or not e.action.endswith(".view")
                ]
                if wanted:
                    await self._send(receiver, wanted)
                    sent = True
                after = events[-1].seq
                values: dict[str, Any] = {"after_seq": after, "next_at": utcnow() + _HOLD}
                if wanted:
                    values["last_sent_at"] = utcnow()
                await self._repo.save(receiver.id, values)
                await self._repo.commit()
        except sender.SyslogError as exc:
            problem = str(exc)
        except Exception as exc:
            logger.exception("log_receiver_failed", receiver=receiver.name)
            problem = f"It stopped unexpectedly ({type(exc).__name__})"
            await self._repo.rollback()
        await self._note(receiver, problem, sent)
        await self._repo.commit()
        return True

    async def _send(self, receiver: LogReceiverDTO, events: list[AuditEventDTO]) -> None:
        events = await self._events.named(events)
        folders = await self._events.safe_names({e.safe_id for e in events if e.safe_id})
        await self._repo.commit()  # no transaction stays open while the other side reads
        node, company = socket.gethostname(), current_tenant().slug
        await sender.send(
            [
                formats.message(
                    receiver.format, e, company=company, folder=folders.get(e.safe_id), node=node
                )
                for e in events
            ],
            host=receiver.host,
            port=receiver.port,
            transport=receiver.transport,
            counted=receiver.counted,
            ca_pem=receiver.ca_pem,
        )

    async def _note(self, receiver: LogReceiverDTO, problem: str | None, sent: bool) -> None:
        now = utcnow()
        if problem is None:
            values: dict[str, Any] = {"next_at": now}
            if sent:  # with nothing to send, nothing is known
                values |= {"failing_since": None, "last_problem": None, "told": False}
                if receiver.told:
                    await self._record(SYSTEM_ACTOR, "log_receiver.recovered", receiver)
            await self._repo.save(receiver.id, values)
            return
        since = receiver.failing_since or now
        tell = not receiver.told and now - since >= _TELL_AFTER
        await self._repo.save(
            receiver.id,
            {
                "next_at": now + _AGAIN,
                "failing_since": since,
                "last_problem": problem,
                "told": receiver.told or tell,
            },
        )
        if tell:
            await self._notifications.notify(
                [receiver.owner_id],
                kind="log_receiver",
                title=f"The activity log does not reach {receiver.name}",
                body=f"{problem}. PAMX keeps trying, and sends what is missing afterwards.",
                object_type="log_receiver",
                object_id=receiver.id,
            )
            await self._record(
                SYSTEM_ACTOR, "log_receiver.failing", receiver, "failure", problem=problem
            )

    async def _record(
        self,
        actor: Actor,
        action: str,
        receiver: LogReceiverDTO,
        outcome: str = "success",
        /,
        **details: Any,
    ) -> AuditEventDTO:
        return await self._audit.record(
            actor,
            action,
            object_type="log_receiver",
            object_id=receiver.id,
            outcome=outcome,
            details={"name": receiver.name, **details},
        )
