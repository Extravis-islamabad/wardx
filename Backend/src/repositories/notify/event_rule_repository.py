"""Event rules, how far the audit trail has been read for them, and their open tasks."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.notify.event_rule_dto import EventRuleDTO, EventTaskDTO
from src.errors.exceptions import ConflictError
from src.models import EventCursor, EventRule, EventTask, Safe
from src.repositories.base import BaseRepository
from src.repositories.identity.user_names import display_names

_FIELDS = [f for f in EventRuleDTO.__dataclass_fields__ if f not in ("safe_name", "owner_name")]


class EventRuleRepository(BaseRepository):
    async def rules(self, *conditions) -> list[EventRuleDTO]:
        rows = (
            await self._session.execute(
                select(EventRule, Safe.name)
                .outerjoin(Safe, Safe.id == EventRule.safe_id)
                .where(*conditions)
                .order_by(func.lower(EventRule.name))
                .execution_options(populate_existing=True)
            )
        ).all()
        names = await display_names(self._session, {str(r.owner_id) for r, _ in rows})
        return [
            EventRuleDTO(
                **{f: getattr(r, f) for f in _FIELDS},
                safe_name=folder,
                owner_name=names.get(str(r.owner_id), ""),
            )
            for r, folder in rows
        ]

    async def rule(self, rule_id: uuid.UUID) -> EventRuleDTO | None:
        return next(iter(await self.rules(EventRule.id == rule_id)), None)

    async def save(self, rule_id: uuid.UUID | None, values: dict[str, Any]) -> uuid.UUID:
        try:
            if rule_id is None:
                row = EventRule(**values)
                self._session.add(row)
                await self._session.flush()
                return row.id
            await self._session.execute(
                update(EventRule).where(EventRule.id == rule_id).values(**values)
            )
            return rule_id
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("A rule with this name already exists") from exc

    async def delete(self, rule_id: uuid.UUID) -> None:
        await self._session.execute(delete(EventRule).where(EventRule.id == rule_id))

    async def matched(self, rule_id: uuid.UUID, count: int, at: datetime) -> None:
        await self._session.execute(
            update(EventRule)
            .where(EventRule.id == rule_id)
            .values(match_count=EventRule.match_count + count, last_matched_at=at)
        )

    async def note(self, rule_id: uuid.UUID, problem: str | None) -> None:
        await self._session.execute(
            update(EventRule).where(EventRule.id == rule_id).values(last_problem=problem)
        )

    # ── The trail ──

    async def lock_cursor(self) -> int | None:
        """The last event read, held until the transaction ends; None while another node reads."""
        return await self._session.scalar(
            select(EventCursor.last_seq).with_for_update(skip_locked=True)
        )

    async def move_cursor(self, seq: int) -> None:
        await self._session.execute(update(EventCursor).values(last_seq=seq))

    async def parents(self) -> dict[uuid.UUID, uuid.UUID | None]:
        rows = await self._session.execute(select(Safe.id, Safe.parent_id))
        return dict(rows.tuples().all())

    # ── Tasks ──

    async def add_task(self, rule_id: uuid.UUID, kind: str, payload: dict[str, Any]) -> None:
        self._session.add(EventTask(rule_id=rule_id, kind=kind, payload=payload))
        await self._session.flush()

    async def take_task(self, now: datetime, hold: timedelta) -> EventTaskDTO | None:
        """The next task that is due. Should this process die, it is due again after ``hold``."""
        task_id = (
            select(EventTask.id)
            .where(EventTask.next_at <= now)
            .order_by(EventTask.next_at)
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        row = (
            await self._session.execute(
                update(EventTask)
                .where(EventTask.id == task_id)
                .values(next_at=now + hold, attempts=EventTask.attempts + 1)
                .returning(
                    EventTask.id,
                    EventTask.rule_id,
                    EventTask.kind,
                    EventTask.payload,
                    EventTask.attempts,
                )
            )
        ).one_or_none()
        return EventTaskDTO(*row) if row else None

    async def retry_task(self, task_id: uuid.UUID, at: datetime) -> None:
        await self._session.execute(
            update(EventTask).where(EventTask.id == task_id).values(next_at=at)
        )

    async def drop_task(self, task_id: uuid.UUID) -> None:
        await self._session.execute(delete(EventTask).where(EventTask.id == task_id))
