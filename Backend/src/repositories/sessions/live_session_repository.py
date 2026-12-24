"""Watches of running sessions, and messages into them."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update

from src.contracts.dto.sessions.live_session_dto import AttendedDTO
from src.models import SessionMessage, SessionWatch, User
from src.repositories.base import BaseRepository


class LiveSessionRepository(BaseRepository):
    async def watch(self, session_id: uuid.UUID, user_id: uuid.UUID) -> None:
        self._session.add(SessionWatch(session_id=session_id, user_id=user_id))
        await self._session.flush()

    async def still_watching(
        self, session_id: uuid.UUID, user_id: uuid.UUID, now: datetime, since: datetime
    ) -> bool:
        """Whether this person watches it, seen last at or after ``since``; seen now if so."""
        rows = await self._session.execute(
            update(SessionWatch)
            .where(
                SessionWatch.session_id == session_id,
                SessionWatch.user_id == user_id,
                SessionWatch.last_seen_at >= since,
            )
            .values(last_seen_at=now)
            .returning(SessionWatch.id)
        )
        return rows.first() is not None

    async def add_message(self, session_id: uuid.UUID, sent_by: uuid.UUID, text: str) -> None:
        self._session.add(SessionMessage(session_id=session_id, sent_by=sent_by, text=text))
        await self._session.flush()

    async def attend(
        self, session_ids: list[uuid.UUID], now: datetime, since: datetime
    ) -> AttendedDTO:
        """Who is watched, and the messages to show; those are taken with this."""
        watched = await self._session.scalars(
            select(SessionWatch.session_id)
            .where(SessionWatch.session_id.in_(session_ids), SessionWatch.last_seen_at >= since)
            .distinct()
        )
        taken = await self._session.execute(
            update(SessionMessage)
            .where(SessionMessage.session_id.in_(session_ids), SessionMessage.shown_at.is_(None))
            .values(shown_at=now)
            .where(User.id == SessionMessage.sent_by)
            .returning(
                SessionMessage.created_at,
                SessionMessage.session_id,
                User.username,
                SessionMessage.text,
            )
            .execution_options(synchronize_session=False)
        )
        return AttendedDTO(
            set(watched.all()),
            [(session, f"{name}: {text}") for _, session, name, text in sorted(taken.all())],
        )
