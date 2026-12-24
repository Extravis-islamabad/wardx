"""The mail server, people's wishes about e-mail, and notifications still to be mailed."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert

from src.contracts.dto.notify.mail_dto import DueMailDTO, MailServerDTO, topic_of
from src.models import MailPreference, MailServer, Notification, User, utcnow
from src.repositories.base import BaseRepository

_FIELDS = MailServerDTO.__dataclass_fields__
_AT_ONCE = 50


class MailRepository(BaseRepository):
    # ── The server ──

    async def server(self) -> MailServerDTO | None:
        row = await self._session.scalar(
            select(MailServer).execution_options(populate_existing=True)
        )
        return MailServerDTO(**{f: getattr(row, f) for f in _FIELDS}) if row else None

    async def create(self, values: dict[str, Any]) -> uuid.UUID:
        row = MailServer(**values)
        self._session.add(row)
        await self._session.flush()
        return row.id

    async def update(self, values: dict[str, Any]) -> None:
        await self._session.execute(update(MailServer).values(**values))

    async def delete(self) -> None:
        await self._session.execute(delete(MailServer))
        await self._session.execute(
            update(Notification)
            .where(Notification.mail_next_at.is_not(None))
            .values(mail_next_at=None)
        )

    # ── Wishes ──

    async def without(self, user_id: uuid.UUID) -> list[str]:
        return (
            await self._session.scalar(
                select(MailPreference.without).where(MailPreference.user_id == user_id)
            )
        ) or []

    async def set_without(self, user_id: uuid.UUID, topics: list[str]) -> None:
        await self._session.execute(
            insert(MailPreference)
            .values(user_id=user_id, without=topics)
            .on_conflict_do_update(
                index_elements=[MailPreference.user_id], set_={"without": topics}
            )
        )

    async def wanting(self, user_ids: Iterable[uuid.UUID], kind: str) -> set[uuid.UUID]:
        """Whom of these to write to about this kind of thing."""
        rows = await self._session.execute(
            select(User.id, MailPreference.without)
            .outerjoin(MailPreference, MailPreference.user_id == User.id)
            .where(
                User.id.in_([*user_ids]),
                User.is_active,
                User.email.is_not(None),
                select(MailServer.id).where(MailServer.enabled).exists(),
            )
        )
        return {user_id for user_id, without in rows if topic_of(kind) not in (without or [])}

    # ── Still to be mailed ──

    async def take(self, now: datetime, hold: timedelta, too_old: datetime) -> DueMailDTO | None:
        """What is due for one person, kept from other processes for ``hold``."""
        someone = await self._session.scalar(
            select(Notification.user_id)
            .where(Notification.mail_next_at <= now)
            .order_by(Notification.mail_next_at)
            .limit(1)
        )
        if someone is None:
            return None
        rows = (
            await self._session.scalars(
                select(Notification)
                .where(Notification.user_id == someone, Notification.mail_next_at <= now)
                .order_by(Notification.created_at)
                .limit(_AT_ONCE)
                .with_for_update(skip_locked=True)
            )
        ).all()
        for row in rows:
            row.mail_next_at = now + hold
            row.mail_attempts += 1
        await self._session.flush()
        return DueMailDTO(
            someone,
            [r.id for r in rows],
            [(r.title, r.body) for r in rows if r.read_at is None and r.created_at > too_old],
            max((r.mail_attempts for r in rows), default=0),
        )

    async def later(self, ids: list[uuid.UUID], at: datetime | None) -> None:
        """Try these again at ``at``; None: they are done with."""
        await self._session.execute(
            update(Notification).where(Notification.id.in_(ids)).values(mail_next_at=at)
        )

    async def went(self, problem: str | None) -> None:
        now = utcnow()
        await self.update(
            {"last_problem": problem, "last_problem_at": now}
            if problem
            else {"last_problem": None, "last_problem_at": None, "last_sent_at": now}
        )
