"""What is in each kind of report."""

from __future__ import annotations

from datetime import datetime

from src.contracts.dto.audit.audit_event_dto import AuditFilterDTO
from src.contracts.dto.reports.report_dto import (
    ACTIVITY,
    CREDENTIAL_USE,
    FOLDER_ACCESS,
    TableDTO,
)
from src.repositories.audit.audit_event_repository import AuditEventRepository
from src.repositories.reports.report_repository import ReportRepository
from src.services.reports.csv_table import EVENT_HEADER, event_row

ROW_LIMIT = 50_000

# Someone, or an application, got at a password or used it.
USE_ACTIONS = frozenset(
    {
        "checkout.create",
        "secret.reveal",
        "secret.emergency_reveal",
        "session.start",
        "secret.app_fetch",
    }
)


class ReportBuilder:
    def __init__(self, reports: ReportRepository, events: AuditEventRepository) -> None:
        self._reports = reports
        self._events = events

    async def build(self, kind: str, since: datetime, until: datetime) -> TableDTO:
        if kind == ACTIVITY:
            return await self._activity(since, until)
        if kind == CREDENTIAL_USE:
            return await self._credential_use(since, until)
        if kind == FOLDER_ACCESS:
            return await self._folder_access()
        return await self._passwords(until)

    async def _activity(self, since: datetime, until: datetime) -> TableDTO:
        filters = AuditFilterDTO(since=since, until=until, hide_views=True)
        events, total = await self._events.list(filters, page=1, page_size=ROW_LIMIT)
        return TableDTO(
            EVENT_HEADER, [event_row(e) for e in events], len(events), total > len(events)
        )

    async def _credential_use(self, since: datetime, until: datetime) -> TableDTO:
        filters = AuditFilterDTO(since=since, until=until, actions=USE_ACTIONS)
        events, total = await self._events.list(filters, page=1, page_size=ROW_LIMIT)
        folders = await self._events.safe_names({e.safe_id for e in events if e.safe_id})
        header = ("time_utc", "person", "action", "account", "folder", "outcome", "source_ip")
        rows = [
            (
                e.occurred_at,
                e.actor_name,
                e.action,
                e.object_name or e.object_id,
                folders.get(e.safe_id),
                e.outcome,
                e.source_ip,
            )
            for e in events
        ]
        return TableDTO(header, rows, len(rows), total > len(rows))

    async def _folder_access(self) -> TableDTO:
        rows = await self._reports.folder_access(ROW_LIMIT + 1)
        header = ("folder", "folder_id", "member_type", "member", "may", "set_on_folder")
        return TableDTO(header, rows[:ROW_LIMIT], min(len(rows), ROW_LIMIT), len(rows) > ROW_LIMIT)

    async def _passwords(self, now: datetime) -> TableDTO:
        found = await self._reports.passwords(ROW_LIMIT + 1)
        header = (
            "account",
            "target",
            "platform",
            "folder",
            "type",
            "password_set_utc",
            "password_age_days",
            "last_rotated_utc",
            "last_rotation",
            "last_verified_utc",
            "verify_result",
            "risks",
        )
        rows = [
            (*row[:6], (now - row[5]).days if row[5] else None, *row[6:10], ", ".join(row[10]))
            for row in found[:ROW_LIMIT]
        ]
        return TableDTO(header, rows, len(rows), len(found) > ROW_LIMIT)
