"""Ticket systems and the notes still to be written on their tickets."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.access.ticket_system_dto import TicketNoteDTO, TicketSystemDTO
from src.errors.exceptions import ConflictError
from src.models import Safe, TicketNote, TicketSystem
from src.repositories.base import BaseRepository

_FIELDS = [f for f in TicketSystemDTO.__dataclass_fields__ if f != "folders"]


class TicketSystemRepository(BaseRepository):
    async def systems(self, *conditions) -> list[TicketSystemDTO]:
        folders = (
            select(func.count())
            .where(Safe.ticket_system_id == TicketSystem.id)
            .correlate(TicketSystem)
            .scalar_subquery()
        )
        rows = await self._session.execute(
            select(TicketSystem, folders)
            .where(*conditions)
            .order_by(func.lower(TicketSystem.name))
            .execution_options(populate_existing=True)
        )
        return [
            TicketSystemDTO(**{f: getattr(row, f) for f in _FIELDS}, folders=count)
            for row, count in rows.all()
        ]

    async def system(self, system_id: uuid.UUID) -> TicketSystemDTO | None:
        return next(iter(await self.systems(TicketSystem.id == system_id)), None)

    async def save(self, system_id: uuid.UUID | None, values: dict[str, Any]) -> uuid.UUID:
        try:
            if system_id is None:
                row = TicketSystem(**values)
                self._session.add(row)
                await self._session.flush()
                return row.id
            await self._session.execute(
                update(TicketSystem).where(TicketSystem.id == system_id).values(**values)
            )
            return system_id
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("A ticket system with this name already exists") from exc

    async def delete(self, system_id: uuid.UUID) -> None:
        await self._session.execute(delete(TicketSystem).where(TicketSystem.id == system_id))

    async def checked(self, system_id: uuid.UUID, problem: str | None, at: datetime) -> None:
        await self._session.execute(
            update(TicketSystem)
            .where(TicketSystem.id == system_id)
            .values(last_problem=problem, last_checked_at=at)
        )

    # ── Notes ──

    async def add_note(self, system_id: uuid.UUID, ticket: str, body: str) -> None:
        self._session.add(TicketNote(system_id=system_id, ticket=ticket, body=body))
        await self._session.flush()

    async def take_note(self, now: datetime, hold: timedelta) -> TicketNoteDTO | None:
        """The next note that is due. Should this process die, it is due again after ``hold``."""
        note_id = (
            select(TicketNote.id)
            .where(TicketNote.next_at <= now)
            .order_by(TicketNote.next_at, TicketNote.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
            .scalar_subquery()
        )
        row = (
            await self._session.execute(
                update(TicketNote)
                .where(TicketNote.id == note_id)
                .values(next_at=now + hold, attempts=TicketNote.attempts + 1)
                .returning(
                    TicketNote.id,
                    TicketNote.system_id,
                    TicketNote.ticket,
                    TicketNote.body,
                    TicketNote.attempts,
                )
            )
        ).one_or_none()
        return TicketNoteDTO(*row) if row else None

    async def retry_note(self, note_id: uuid.UUID, at: datetime) -> None:
        await self._session.execute(
            update(TicketNote).where(TicketNote.id == note_id).values(next_at=at)
        )

    async def drop_note(self, note_id: uuid.UUID) -> None:
        await self._session.execute(delete(TicketNote).where(TicketNote.id == note_id))
