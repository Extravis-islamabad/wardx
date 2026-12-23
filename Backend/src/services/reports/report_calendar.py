"""When a scheduled report is due, and which stretch of time it covers."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from src.contracts.dto.reports.report_dto import ScheduleDTO


def _midnight(at: datetime) -> datetime:
    return at.replace(hour=0, minute=0, second=0, microsecond=0)


def next_due(s: ScheduleDTO, after: datetime) -> datetime:
    """The first time the schedule falls on, later than ``after``."""
    local = after.astimezone(ZoneInfo(s.time_zone))
    due = _midnight(local).replace(hour=s.hour)
    if s.frequency == "weekly":
        due += timedelta(days=(s.weekday - due.weekday()) % 7)
    elif s.frequency == "monthly":
        due = due.replace(day=s.month_day)
    if due.astimezone(UTC) <= after:
        if s.frequency == "monthly":
            due = (due.replace(day=1) + timedelta(days=32)).replace(day=s.month_day)
        else:
            due += timedelta(days=7 if s.frequency == "weekly" else 1)
    return due.astimezone(UTC)


def period(s: ScheduleDTO, at: datetime) -> tuple[datetime, datetime]:
    """The last whole day, seven days or calendar month before ``at``, in local time."""
    end = _midnight(at.astimezone(ZoneInfo(s.time_zone)))
    if s.frequency == "monthly":
        end = end.replace(day=1)
        start = (end - timedelta(days=1)).replace(day=1)
    else:
        start = end - timedelta(days=7 if s.frequency == "weekly" else 1)
    return start.astimezone(UTC), end.astimezone(UTC)
