"""Report response shapes."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ScheduleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    kind: str
    custom_id: uuid.UUID | None
    frequency: str
    hour: int
    weekday: int
    month_day: int
    time_zone: str
    enabled: bool
    recipients: list[uuid.UUID]
    owner_name: str
    due_at: datetime | None
    started_at: datetime | None
    last_run_at: datetime | None
    last_ok: bool | None
    last_detail: str | None


class ReportFileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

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


class ReaderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
