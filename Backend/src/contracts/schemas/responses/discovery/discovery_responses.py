"""Discovery response shapes."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class _FromDto(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID


class SourceResponse(_FromDto):
    name: str
    kind: str
    cidrs: list[str]
    site_id: uuid.UUID | None = None
    ports: list[int]
    account_id: uuid.UUID | None
    account_label: str | None
    interval_hours: int | None
    enabled: bool
    owner_name: str
    due_at: datetime | None
    started_at: datetime | None
    last_run_at: datetime | None
    last_ok: bool | None
    last_detail: str | None
    new_count: int


class FindingResponse(_FromDto):
    source_id: uuid.UUID
    source_name: str
    kind: str
    address: str
    port: int
    platform: str
    protocol: str
    username: str
    privileged: bool
    detail: str | None
    target_id: uuid.UUID | None
    target_name: str | None
    status: str
    first_seen_at: datetime
    last_seen_at: datetime
    gone: bool


class RuleResponse(_FromDto):
    name: str
    position: int
    enabled: bool
    kind: str
    platform: str | None
    pattern: str
    privileged_only: bool
    action: str
    safe_id: uuid.UUID | None
    safe_name: str | None
    owner_name: str


class ImportResponse(BaseModel):
    imported: int
    # What was left, and why: "root on app-01: ...".
    problems: list[str]
