"""Report DTOs."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

ACTIVITY = "activity"
CREDENTIAL_USE = "credential_use"
FOLDER_ACCESS = "folder_access"
PASSWORDS = "passwords"
# One that people put together themselves.
CUSTOM = "custom"
# About a stretch of time; the others say how things are when they are made.
PERIOD_KINDS = frozenset({ACTIVITY, CREDENTIAL_USE})


@dataclass(frozen=True)
class ScheduleDTO:
    id: uuid.UUID
    name: str
    kind: str
    frequency: str
    hour: int
    weekday: int
    month_day: int
    time_zone: str
    enabled: bool
    recipients: list[uuid.UUID]
    owner_id: uuid.UUID
    owner_name: str
    due_at: datetime | None
    started_at: datetime | None
    last_run_at: datetime | None
    last_ok: bool | None
    last_detail: str | None
    custom_id: uuid.UUID | None = None


@dataclass(frozen=True)
class ReportFileDTO:
    id: uuid.UUID
    schedule_id: uuid.UUID
    name: str
    kind: str
    period_from: datetime | None
    period_to: datetime
    row_count: int
    truncated: bool
    size_bytes: int
    sha256: str
    created_at: datetime
    dataset: str | None = None


@dataclass(frozen=True)
class ReaderDTO:
    """Someone who may read reports."""

    id: uuid.UUID
    name: str


@dataclass(frozen=True)
class TableDTO:
    header: tuple[str, ...]
    rows: Iterable[tuple[Any, ...]]
    count: int
    truncated: bool = False
