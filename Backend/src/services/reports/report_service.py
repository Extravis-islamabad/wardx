"""Scheduled reports: who may see them, making them, and handing them out.

Reports hold what the audit trail holds, so everything here needs ``audit.view``. One is made
with the rights of whoever saved its schedule last, checked when it is made. The audit trail
keeps the SHA-256 of every file, so a copy can be compared with what PAMX made.
"""

from __future__ import annotations

import gzip
import hashlib
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import structlog

from src.contracts.dto.reports.custom_report_dto import DefinitionDTO
from src.contracts.dto.reports.report_dto import (
    CUSTOM,
    PERIOD_KINDS,
    ReaderDTO,
    ReportFileDTO,
    ScheduleDTO,
    TableDTO,
)
from src.core.context import SYSTEM_ACTOR, Actor
from src.errors.exceptions import AppError, ConflictError, ForbiddenError, NotFoundError
from src.models.base import utcnow
from src.repositories.reports.report_repository import ReportRepository
from src.services.audit.audit_service import AuditService
from src.services.notify.notification_service import NotificationService
from src.services.reports import report_calendar
from src.services.reports.csv_table import to_csv
from src.services.reports.custom_report_service import (
    CustomReportService,
    InvalidReport,
    checked,
    may_read,
)
from src.services.reports.report_builder import ReportBuilder

logger = structlog.get_logger(__name__)

STALE = timedelta(minutes=30)
FILES_KEPT = 30


class ReportService:
    def __init__(
        self,
        repo: ReportRepository,
        builder: ReportBuilder,
        audit: AuditService,
        notifications: NotificationService,
        readers: Callable[[], Awaitable[dict[uuid.UUID, str]]],
        custom: CustomReportService,
        actor_for: Callable[[uuid.UUID], Awaitable[Actor | None]],
    ) -> None:
        self._repo = repo
        self._builder = builder
        self._audit = audit
        self._notifications = notifications
        # Everyone active who holds audit.view: id and display name.
        self._readers = readers
        self._custom = custom
        self._actor_for = actor_for

    # ── Schedules ──

    async def readers(self) -> list[ReaderDTO]:
        found = [ReaderDTO(uid, name) for uid, name in (await self._readers()).items()]
        return sorted(found, key=lambda r: r.name.lower())

    async def schedules(self) -> list[ScheduleDTO]:
        return await self._repo.schedules()

    async def save(
        self, actor: Actor, schedule_id: uuid.UUID | None, values: dict[str, Any]
    ) -> ScheduleDTO:
        if schedule_id:
            await self._schedule(schedule_id)
        try:
            ZoneInfo(values["time_zone"])
        except (KeyError, ValueError, OSError) as exc:
            raise InvalidReport("Unknown time zone") from exc
        if values["kind"] != CUSTOM:
            values["custom_id"] = None
        elif values["custom_id"] is None:
            raise InvalidReport("Choose which report to make")
        else:
            report = await self._custom.get(values["custom_id"])
            checked(actor, DefinitionDTO.of(report.definition))
        values["recipients"] = list(dict.fromkeys(values["recipients"]))
        if set(values["recipients"]) - (await self._readers()).keys():
            raise InvalidReport("Only people who may see the audit trail can receive reports")
        saved = await self._repo.save(schedule_id, {**values, "owner_id": actor.id, "due_at": None})
        schedule = await self._schedule(saved)
        if schedule.enabled:
            due = report_calendar.next_due(schedule, utcnow())
            await self._repo.save(saved, {"due_at": due})
        await self._record(
            actor,
            "report.schedule_update" if schedule_id else "report.schedule_create",
            schedule,
            kind=schedule.kind,
            frequency=schedule.frequency,
            enabled=schedule.enabled,
            recipients=[str(r) for r in schedule.recipients],
        )
        return await self._schedule(saved)

    async def delete(self, actor: Actor, schedule_id: uuid.UUID) -> None:
        schedule = await self._schedule(schedule_id)
        await self._repo.delete(schedule_id)
        await self._record(actor, "report.schedule_delete", schedule)

    async def run_now(self, actor: Actor, schedule_id: uuid.UUID) -> ScheduleDTO:
        schedule = await self._schedule(schedule_id)
        if schedule.started_at and schedule.started_at > utcnow() - STALE:
            raise ConflictError("This report is being made right now")
        await self._repo.save(schedule_id, {"due_at": utcnow()})
        await self._record(actor, "report.request", schedule)
        return await self._schedule(schedule_id)

    async def _schedule(self, schedule_id: uuid.UUID) -> ScheduleDTO:
        schedule = await self._repo.schedule(schedule_id)
        if schedule is None:
            raise NotFoundError("Report not found")
        return schedule

    async def _record(self, actor: Actor, action: str, what: Any, /, **details: Any) -> None:
        await self._audit.record(
            actor,
            action,
            object_type="report",
            object_id=what.id,
            details={"name": what.name, **details},
        )
        await self._repo.commit()

    # ── Making one (the scheduler) ──

    async def due(self) -> list[uuid.UUID]:
        return await self._repo.due(utcnow(), STALE)

    async def run(self, schedule_id: uuid.UUID) -> bool:
        """Make a report that is due; False when another node took it first."""
        now = utcnow()
        claimed = await self._repo.claim(schedule_id, now, STALE)
        await self._repo.commit()
        if not claimed:
            return False
        schedule = await self._schedule(schedule_id)
        readers = await self._readers()
        changes: dict[str, Any] = {
            "started_at": None,
            "last_run_at": now,
            "last_ok": False,
            "due_at": report_calendar.next_due(schedule, now) if schedule.enabled else None,
        }
        details: dict[str, Any] = {}
        if schedule.owner_id not in readers:
            changes["due_at"] = None
            summary = (
                f"{schedule.owner_name}, who saved this report, may no longer see the audit "
                "trail. Someone who may has to save it again."
            )
        else:
            try:
                file = await self._make(schedule, now)
                changes["last_ok"] = True
                summary = f"{file.row_count} rows"
                summary += ", the newest only: there were more" if file.truncated else ""
                details = {"file_id": str(file.id), "sha256": file.sha256, "rows": file.row_count}
                await self._notifications.notify(
                    set(schedule.recipients) & readers.keys(),
                    kind="report.ready",
                    title=f"Report ready: {schedule.name}",
                    body=summary,
                    object_type="report",
                    object_id=schedule.id,
                )
            except AppError as exc:
                await self._repo.rollback()
                summary = exc.message
            except Exception as exc:
                logger.exception("report_failed", report=schedule.name)
                await self._repo.rollback()
                summary = f"The report could not be made ({type(exc).__name__})"
        await self._repo.save(schedule_id, {**changes, "last_detail": summary})
        await self._audit.record(
            SYSTEM_ACTOR,
            "report.create",
            object_type="report",
            object_id=schedule_id,
            outcome="success" if changes["last_ok"] else "failure",
            details={"name": schedule.name, "result": summary, **details},
        )
        await self._repo.commit()
        return True

    async def _table(
        self, schedule: ScheduleDTO, since: datetime, until: datetime
    ) -> tuple[TableDTO, str | None]:
        if schedule.kind != CUSTOM:
            return await self._builder.build(schedule.kind, since, until), None
        definition = DefinitionDTO.of((await self._custom.get(schedule.custom_id)).definition)
        owner = await self._actor_for(schedule.owner_id)
        if owner is None:
            raise ForbiddenError(f"{schedule.owner_name} is no longer active")
        return await self._custom.table(owner, definition), definition.dataset

    async def _make(self, schedule: ScheduleDTO, now: datetime) -> ReportFileDTO:
        since, until = report_calendar.period(schedule, now)
        covers_period = schedule.kind in PERIOD_KINDS
        if not covers_period:
            until = now
        table, dataset = await self._table(schedule, since, until)
        data = to_csv(table.header, table.rows).encode("utf-8-sig")  # Excel needs the mark
        file_id = await self._repo.add_file(
            {
                "schedule_id": schedule.id,
                "name": schedule.name,
                "kind": schedule.kind,
                "dataset": dataset,
                "period_from": since if covers_period else None,
                "period_to": until,
                "row_count": table.count,
                "truncated": table.truncated,
                "size_bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
                "content": gzip.compress(data),
                "created_at": now,
            }
        )
        await self._repo.keep_newest(schedule.id, FILES_KEPT)
        return (await self._repo.file(file_id))[0]

    # ── Files ──

    async def files(
        self, schedule_id: uuid.UUID | None, *, page: int, page_size: int
    ) -> tuple[list[ReportFileDTO], int]:
        return await self._repo.files(schedule_id, page=page, page_size=page_size)

    async def download(self, actor: Actor, file_id: uuid.UUID) -> tuple[ReportFileDTO, bytes]:
        found = await self._repo.file(file_id)
        if found is None:
            raise NotFoundError("Report not found")
        file, content = found
        if file.dataset and not may_read(actor, file.dataset):
            raise ForbiddenError("You may not see everything this report holds")
        await self._audit.record(
            actor,
            "report.download",
            object_type="report",
            object_id=file.schedule_id,
            details={"name": file.name, "file_id": str(file.id), "sha256": file.sha256},
        )
        await self._repo.commit()
        return file, gzip.decompress(content)
