"""Devices that show notifications, and notifications still to be sent to them."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert

from src.contracts.dto.notify.push_dto import DuePushDTO, PushDeviceDTO
from src.models import Notification, PushDevice, PushKey, User, utcnow
from src.repositories.base import BaseRepository

_FIELDS = PushDeviceDTO.__dataclass_fields__


def _to_dto(row: PushDevice) -> PushDeviceDTO:
    return PushDeviceDTO(**{f: getattr(row, f) for f in _FIELDS})


class PushRepository(BaseRepository):
    # ── The key ──

    async def key(self) -> tuple[uuid.UUID, str] | None:
        row = (await self._session.execute(select(PushKey.id, PushKey.public_key))).first()
        return (row.id, row.public_key) if row else None

    async def add_key(self, key_id: uuid.UUID, public_key: str) -> bool:
        """False when another process was first."""
        added = await self._session.execute(
            insert(PushKey).values(id=key_id, public_key=public_key).on_conflict_do_nothing()
        )
        return bool(added.rowcount)

    # ── Devices ──

    async def devices(self, user_id: uuid.UUID) -> list[PushDeviceDTO]:
        rows = await self._session.scalars(
            select(PushDevice)
            .where(PushDevice.user_id == user_id)
            .order_by(PushDevice.created_at)
            .execution_options(populate_existing=True)
        )
        return [_to_dto(r) for r in rows]

    async def count(self, user_id: uuid.UUID) -> int:
        return await self._session.scalar(
            select(func.count()).select_from(PushDevice).where(PushDevice.user_id == user_id)
        )

    async def save(self, user_id: uuid.UUID, endpoint: str, values: dict) -> uuid.UUID:
        """A browser has one address: with somebody else signed in there, it is theirs now."""
        values = {**values, "user_id": user_id, "last_problem": None}
        return await self._session.scalar(
            insert(PushDevice)
            .values(id=uuid.uuid4(), endpoint=endpoint, created_at=utcnow(), **values)
            .on_conflict_do_update(index_elements=[PushDevice.endpoint], set_=values)
            .returning(PushDevice.id)
        )

    async def remove(self, device_id: uuid.UUID) -> None:
        await self._session.execute(delete(PushDevice).where(PushDevice.id == device_id))

    async def went(self, device_id: uuid.UUID, problem: str | None) -> None:
        values = {"last_problem": problem}
        if problem is None:
            values["last_sent_at"] = utcnow()
        await self._session.execute(
            update(PushDevice).where(PushDevice.id == device_id).values(**values)
        )

    async def having(self, user_ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
        """Who of these has a device to send to."""
        return set(
            await self._session.scalars(
                select(PushDevice.user_id)
                .join(User, User.id == PushDevice.user_id)
                .where(PushDevice.user_id.in_([*user_ids]), User.is_active)
            )
        )

    # ── Still to be sent ──

    async def take(self, now: datetime, hold: timedelta, too_old: datetime) -> DuePushDTO | None:
        """The next one that is due, kept from other processes for ``hold``."""
        row = await self._session.scalar(
            select(Notification)
            .where(Notification.push_next_at <= now)
            .order_by(Notification.push_next_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if row is None:
            return None
        row.push_next_at = now + hold
        row.push_attempts += 1
        await self._session.flush()
        active = await self._session.scalar(select(User.is_active).where(User.id == row.user_id))
        return DuePushDTO(
            id=row.id,
            user_id=row.user_id,
            kind=row.kind,
            title=row.title,
            body=row.body,
            object_type=row.object_type,
            wanted=bool(active) and row.read_at is None and row.created_at > too_old,
            attempts=row.push_attempts,
        )

    async def later(self, notification_id: uuid.UUID, at: datetime | None) -> None:
        """Try it again at ``at``; None: it is done with."""
        await self._session.execute(
            update(Notification).where(Notification.id == notification_id).values(push_next_at=at)
        )
