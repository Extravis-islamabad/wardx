"""Append-only audit events (audit.events). A trigger refuses UPDATE and DELETE."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import replace
from datetime import datetime, timedelta

from sqlalchemy import Row, and_, func, literal, or_, select, text, union

from src.contracts.dto.audit.audit_event_dto import AuditEventDTO, AuditFilterDTO
from src.contracts.dto.dashboard.stats_dto import AuditStatsDTO
from src.models import (
    AccessRequest,
    Account,
    App,
    AuditEvent,
    Checkout,
    CustomRole,
    GatewaySession,
    RotationJob,
    Safe,
    Target,
    User,
)
from src.repositories.base import BaseRepository

_AUDIT_LOCK_KEY = 0x5741_5244_00A1


def _to_dto(row: AuditEvent | Row) -> AuditEventDTO:
    return AuditEventDTO(
        seq=row.seq,
        id=row.id,
        occurred_at=row.occurred_at,
        actor_id=row.actor_id,
        actor_name=row.actor_name,
        action=row.action,
        object_type=row.object_type,
        object_id=row.object_id,
        outcome=row.outcome,
        source_ip=row.source_ip,
        details=row.details,
        prev_hash=row.prev_hash,
        hash=row.hash,
        key_version=row.key_version,
        safe_id=row.safe_id,
    )


_VIA_ACCOUNT = {
    "request": AccessRequest,
    "checkout": Checkout,
    "session": GatewaySession,
    "rotation_job": RotationJob,
}


def _safe_objects(safe_id):
    """The safe, the accounts in it now, and those accounts' requests and check-outs
    (the fallback for events written before they carried a safe_id)."""
    accounts = select(Account.id).where(Account.safe_id == safe_id)
    return union(
        select(literal(safe_id).label("id")),
        accounts,
        select(AccessRequest.id).where(AccessRequest.account_id.in_(accounts)),
        select(Checkout.id).where(Checkout.account_id.in_(accounts)),
    )


# How each kind of object is called on the trail.
_ACCOUNT_NAME = Account.username + " on " + Target.name
_NAMES = {
    "user": select(User.id, User.username),
    "safe": select(Safe.id, Safe.name),
    "target": select(Target.id, Target.name),
    "app": select(App.id, App.name),
    "role": select(CustomRole.id, CustomRole.name),
    "account": select(Account.id, _ACCOUNT_NAME).join(Target, Target.id == Account.target_id),
    **{
        kind: select(model.id, _ACCOUNT_NAME)
        .join(Account, Account.id == model.account_id)
        .join(Target, Target.id == Account.target_id)
        for kind, model in _VIA_ACCOUNT.items()
    },
}
_NAME_BATCH = 5000


class AuditEventRepository(BaseRepository):
    async def named(self, events: list[AuditEventDTO]) -> list[AuditEventDTO]:
        """The events with the current name of what each is about, one query per kind."""
        ids: dict[str, set[uuid.UUID]] = {}
        for e in events:
            if e.object_id and e.object_type in _NAMES:
                ids.setdefault(e.object_type, set()).add(e.object_id)
        names: dict[tuple[str, uuid.UUID], str] = {}
        for kind, wanted in ids.items():
            query = _NAMES[kind]
            key = query.selected_columns[0]
            todo = [*wanted]
            for start in range(0, len(todo), _NAME_BATCH):
                batch = todo[start : start + _NAME_BATCH]
                rows = await self._session.execute(query.where(key.in_(batch)))
                names.update({(kind, object_id): name for object_id, name in rows.all()})
        return [
            replace(e, object_name=names.get((e.object_type or "", e.object_id)))
            if e.object_id
            else e
            for e in events
        ]

    async def safe_names(self, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
        rows = await self._session.execute(select(Safe.id, Safe.name).where(Safe.id.in_([*ids])))
        return dict(rows.tuples().all())

    async def lock_chain(self) -> None:
        """Serialise appends until the transaction ends: each event needs the hash before it."""
        await self._session.execute(
            text("SELECT pg_advisory_xact_lock(:k)"), {"k": _AUDIT_LOCK_KEY}
        )

    async def last_unkeyed_seq(self) -> int:
        """The newest legacy (pre-HMAC) event, or 0 when there are none."""
        return (
            await self._session.scalar(
                select(func.max(AuditEvent.seq)).where(AuditEvent.key_version.is_(None))
            )
        ) or 0

    async def last_hash(self) -> str | None:
        return await self._session.scalar(
            select(AuditEvent.hash).order_by(AuditEvent.seq.desc()).limit(1)
        )

    async def safe_of(self, kind: str, object_id: uuid.UUID) -> uuid.UUID | None:
        """The current safe of an account, or of the account behind a request, check-out
        or gateway session (None when it no longer exists)."""
        account_id = await self.account_of(kind, object_id)
        if account_id is None:
            return None
        return await self._session.scalar(select(Account.safe_id).where(Account.id == account_id))

    async def account_of(self, kind: str, object_id: uuid.UUID) -> uuid.UUID | None:
        if kind == "account":
            return object_id
        model = _VIA_ACCOUNT.get(kind)
        if model is None:
            return None
        return await self._session.scalar(select(model.account_id).where(model.id == object_id))

    async def add(self, event: AuditEvent) -> AuditEventDTO:
        self._session.add(event)
        await self._session.flush()
        return _to_dto(event)

    async def events_after(self, seq: int, limit: int) -> list[AuditEventDTO]:
        return [_to_dto(row) for row in await self.batch_after(seq, limit)]

    async def batch_after(self, seq: int, limit: int) -> Sequence[Row]:
        # Plain rows, not entities: keeps a long chain walk out of the identity map.
        return (
            await self._session.execute(
                select(*AuditEvent.__table__.c)
                .where(AuditEvent.seq > seq)
                .order_by(AuditEvent.seq)
                .limit(limit)
            )
        ).all()

    async def stats(self, now: datetime) -> AuditStatsDTO:
        """KPI counts over the whole trail, one query; windows end at ``now``."""
        day = AuditEvent.occurred_at >= now - timedelta(days=1)
        week = AuditEvent.occurred_at >= now - timedelta(days=7)
        row = (
            await self._session.execute(
                select(
                    func.count(),
                    func.count().filter(day),
                    func.count().filter(week),
                    func.count().filter(
                        day, AuditEvent.action == "auth.login", AuditEvent.outcome == "success"
                    ),
                    func.count().filter(day, AuditEvent.action == "secret.reveal"),
                    func.count().filter(week, AuditEvent.action == "secret.emergency_reveal"),
                    func.count().filter(week, AuditEvent.action == "session.command_blocked"),
                ).select_from(AuditEvent)
            )
        ).one()
        return AuditStatsDTO(*row)

    async def list(
        self, filters: AuditFilterDTO, *, page: int, page_size: int
    ) -> tuple[list[AuditEventDTO], int]:
        conditions = []
        if filters.action:
            conditions.append(AuditEvent.action == filters.action)
        if filters.actions:
            conditions.append(AuditEvent.action.in_(filters.actions))
        if filters.search:
            term = filters.search.strip()
            conditions.append(
                or_(
                    *(
                        column.icontains(term, autoescape=True)
                        for column in (
                            AuditEvent.actor_name,
                            AuditEvent.action,
                            AuditEvent.object_type,
                            AuditEvent.source_ip,
                        )
                    )
                )
            )
        if filters.outcome:
            conditions.append(AuditEvent.outcome == filters.outcome)
        if filters.hide_views:
            conditions.append(AuditEvent.action.not_like("%.view"))
        if filters.actor_id:
            conditions.append(AuditEvent.actor_id == filters.actor_id)
        if filters.object_id:
            conditions.append(AuditEvent.object_id == filters.object_id)
        if filters.since:
            conditions.append(AuditEvent.occurred_at >= filters.since)
        if filters.until:
            conditions.append(AuditEvent.occurred_at < filters.until)
        if filters.safe_id:
            conditions.append(
                or_(
                    AuditEvent.safe_id == filters.safe_id,
                    # Events before migration 016 carry no safe: the current mapping.
                    and_(
                        AuditEvent.safe_id.is_(None),
                        AuditEvent.object_id.in_(_safe_objects(filters.safe_id)),
                    ),
                )
            )
        total = await self._session.scalar(
            select(func.count()).select_from(AuditEvent).where(*conditions)
        )
        rows = await self._session.scalars(
            select(AuditEvent)
            .where(*conditions)
            .order_by(AuditEvent.seq.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return await self.named([_to_dto(r) for r in rows]), total or 0
