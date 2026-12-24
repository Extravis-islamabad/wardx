"""Report request shapes."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]


class ScheduleSave(BaseModel):
    name: Name
    kind: Literal["activity", "credential_use", "folder_access", "passwords", "custom"]
    # Which custom report, for "custom".
    custom_id: uuid.UUID | None = None
    frequency: Literal["daily", "weekly", "monthly"]
    hour: int = Field(ge=0, le=23)
    # 0 is Monday; used by weekly reports.
    weekday: int = Field(0, ge=0, le=6)
    # Used by monthly reports; every month has a 28th.
    month_day: int = Field(1, ge=1, le=28)
    time_zone: str = Field("UTC", min_length=1, max_length=64)
    enabled: bool = True
    recipients: list[uuid.UUID] = Field(default_factory=list, max_length=100)
