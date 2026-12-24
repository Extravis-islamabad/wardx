"""Report schedules, the files they made, and the rows of the two "as it is now" reports."""

from __future__ import annotations

import builtins
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased

from src.contracts.dto.reports.report_dto import ReportFileDTO, ScheduleDTO
from src.errors.exceptions import ConflictError
from src.models import Account, ReportFile, ReportSchedule, Safe, SafeMember, Target
from src.repositories.base import BaseRepository
from src.repositories.identity.user_names import display_names

_DTO_FIELDS = tuple(ReportFileDTO.__dataclass_fields__)


class ReportRepository(BaseRepository):
    # ── Schedules ──

    async def _schedules(self, *conditions) -> list[ScheduleDTO]:
        rows = (
            await self._session.scalars(
                select(ReportSchedule)
                .where(*conditions)
                .order_by(func.lower(ReportSchedule.name))
                .execution_options(populate_existing=True)
            )
        ).all()
        names = await display_names(self._session, {str(r.owner_id) for r in rows})
        fields = [f for f in ScheduleDTO.__dataclass_fields__ if f != "owner_name"]
        return [
            ScheduleDTO(
                **{f: getattr(r, f) for f in fields}, owner_name=names.get(str(r.owner_id), "")
            )
            for r in rows
        ]

    async def schedules(self) -> list[ScheduleDTO]:
        return await self._schedules()

    async def schedule(self, schedule_id: uuid.UUID) -> ScheduleDTO | None:
        return next(iter(await self._schedules(ReportSchedule.id == schedule_id)), None)

    async def save(self, schedule_id: uuid.UUID | None, values: dict[str, Any]) -> uuid.UUID:
        try:
            if schedule_id is None:
                row = ReportSchedule(**values)
                self._session.add(row)
                await self._session.flush()
                return row.id
            await self._session.execute(
                update(ReportSchedule).where(ReportSchedule.id == schedule_id).values(**values)
            )
            return schedule_id
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("A report with this name already exists") from exc

    async def delete(self, schedule_id: uuid.UUID) -> None:
        await self._session.execute(delete(ReportSchedule).where(ReportSchedule.id == schedule_id))

    @staticmethod
    def _ready(now: datetime, stale: timedelta):
        return (
            ReportSchedule.due_at <= now,
            # One started longer ago than ``stale`` died with its process.
            or_(ReportSchedule.started_at.is_(None), ReportSchedule.started_at < now - stale),
        )

    async def due(self, now: datetime, stale: timedelta) -> list[uuid.UUID]:
        return list(
            await self._session.scalars(
                select(ReportSchedule.id)
                .where(*self._ready(now, stale))
                .order_by(ReportSchedule.due_at)
                .limit(20)
            )
        )

    async def claim(self, schedule_id: uuid.UUID, now: datetime, stale: timedelta) -> bool:
        result = await self._session.execute(
            update(ReportSchedule)
            .where(ReportSchedule.id == schedule_id, *self._ready(now, stale))
            .values(started_at=now)
        )
        return result.rowcount == 1

    # ── Files ──

    async def add_file(self, values: dict[str, Any]) -> uuid.UUID:
        row = ReportFile(**values)
        self._session.add(row)
        await self._session.flush()
        return row.id

    async def keep_newest(self, schedule_id: uuid.UUID, count: int) -> None:
        newest = (
            select(ReportFile.id)
            .where(ReportFile.schedule_id == schedule_id)
            .order_by(ReportFile.created_at.desc())
            .limit(count)
        )
        await self._session.execute(
            delete(ReportFile).where(
                ReportFile.schedule_id == schedule_id, ReportFile.id.not_in(newest)
            )
        )

    async def files(
        self, schedule_id: uuid.UUID | None, *, page: int, page_size: int
    ) -> tuple[list[ReportFileDTO], int]:
        where = [ReportFile.schedule_id == schedule_id] if schedule_id else []
        total = await self._session.scalar(
            select(func.count()).select_from(ReportFile).where(*where)
        )
        rows = await self._session.scalars(
            select(ReportFile)
            .where(*where)
            .order_by(ReportFile.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return [self._file(r) for r in rows], total or 0

    async def file(self, file_id: uuid.UUID) -> tuple[ReportFileDTO, bytes] | None:
        row = (
            await self._session.execute(
                select(ReportFile, ReportFile.content).where(ReportFile.id == file_id)
            )
        ).one_or_none()
        return (self._file(row[0]), row[1]) if row else None

    @staticmethod
    def _file(row: ReportFile) -> ReportFileDTO:
        return ReportFileDTO(**{f: getattr(row, f) for f in _DTO_FIELDS})

    # ── Rows ──

    async def folder_access(self, limit: int) -> builtins.list[tuple[Any, ...]]:
        """(folder, folder id, member type, member, permissions, folder it comes from)"""
        source = aliased(Safe)
        rows = (
            await self._session.execute(
                select(
                    Safe.name,
                    Safe.id,
                    SafeMember.principal_type,
                    SafeMember.principal_key,
                    SafeMember.permissions,
                    source.name,
                )
                .join(source, source.id == Safe.permission_source_id)
                .join(SafeMember, SafeMember.safe_id == source.id)
                .where(Safe.is_active, Safe.owner_id.is_(None))
                .order_by(func.lower(Safe.name), Safe.id, SafeMember.principal_type)
                .limit(limit)
            )
        ).all()
        names = await display_names(self._session, {key for _, _, kind, key, *_ in rows})
        return [
            (folder, fid, kind, names.get(key, key), ", ".join(sorted(perms)), origin)
            for folder, fid, kind, key, perms, origin in rows
        ]

    async def passwords(self, limit: int) -> builtins.list[tuple[Any, ...]]:
        return [
            tuple(row)
            for row in await self._session.execute(
                select(
                    Account.username,
                    Target.name,
                    Target.platform,
                    Safe.name,
                    Account.secret_type,
                    Account.secret_updated_at,
                    Account.last_rotated_at,
                    Account.last_rotation_status,
                    Account.last_verified_at,
                    Account.sync_status,
                    Account.risk_flags,
                )
                .join(Target, Target.id == Account.target_id)
                .join(Safe, Safe.id == Account.safe_id)
                .where(Safe.owner_id.is_(None))  # personal folders
                .order_by(Account.secret_updated_at.asc().nulls_first(), Account.username)
                .limit(limit)
            )
        ]
