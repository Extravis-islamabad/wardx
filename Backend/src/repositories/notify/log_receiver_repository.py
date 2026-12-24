"""Log servers (notify.log_receivers)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.notify.log_receiver_dto import LogReceiverDTO
from src.errors.exceptions import ConflictError
from src.models import AuditEvent, LogReceiver
from src.repositories.base import BaseRepository

_FIELDS = [f for f in LogReceiverDTO.__dataclass_fields__ if f != "waiting"]


def _to_dto(row: LogReceiver, waiting: int = 0) -> LogReceiverDTO:
    return LogReceiverDTO(**{f: getattr(row, f) for f in _FIELDS}, waiting=waiting)


class LogReceiverRepository(BaseRepository):
    async def all(self, receiver_id: uuid.UUID | None = None) -> list[LogReceiverDTO]:
        waiting = (
            select(func.count())
            .select_from(AuditEvent)
            .where(
                AuditEvent.seq > LogReceiver.after_seq,
                or_(LogReceiver.with_views, AuditEvent.action.not_like("%.view")),
            )
            .correlate(LogReceiver)
            .scalar_subquery()
        )
        query = select(LogReceiver, waiting).order_by(func.lower(LogReceiver.name))
        if receiver_id:
            query = query.where(LogReceiver.id == receiver_id)
        rows = await self._session.execute(query.execution_options(populate_existing=True))
        return [_to_dto(row, count) for row, count in rows.all()]

    async def last_seq(self) -> int:
        return await self._session.scalar(select(func.max(AuditEvent.seq))) or 0

    async def save(self, receiver_id: uuid.UUID | None, values: dict[str, Any]) -> uuid.UUID:
        try:
            if receiver_id is None:
                row = LogReceiver(**values)
                self._session.add(row)
                await self._session.flush()
                return row.id
            await self._session.execute(
                update(LogReceiver).where(LogReceiver.id == receiver_id).values(**values)
            )
            return receiver_id
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("A log server with this name already exists") from exc

    async def delete(self, receiver_id: uuid.UUID) -> None:
        await self._session.execute(delete(LogReceiver).where(LogReceiver.id == receiver_id))

    async def take(self, now: datetime, hold: timedelta) -> LogReceiverDTO | None:
        """One that is due, kept from other processes for ``hold``."""
        due = (
            select(LogReceiver.id)
            .where(LogReceiver.enabled, LogReceiver.next_at <= now)
            .order_by(LogReceiver.next_at)
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        row = await self._session.scalar(
            update(LogReceiver)
            .where(LogReceiver.id == due)
            .values(next_at=now + hold)
            .returning(LogReceiver)
            .execution_options(populate_existing=True)
        )
        return _to_dto(row) if row else None
