"""Custom report response shapes."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class ReportColumn(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    label: str
    type: str
    choices: list[str]


class ReportDataset(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    label: str
    hint: str
    columns: list[ReportColumn]


class CustomReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    definition: dict[str, Any]
    owner_name: str
    updated_at: datetime
    schedules: int


class ReportPreview(BaseModel):
    columns: list[ReportColumn]
    rows: list[list[Any]]
    # There are more rows than are shown.
    more: bool
