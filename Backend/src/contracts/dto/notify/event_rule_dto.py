"""Event rule DTOs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

WEBHOOK = "webhook"
CHANGE_PASSWORD = "change_password"


@dataclass(frozen=True)
class EventRuleDTO:
    id: uuid.UUID
    name: str
    enabled: bool
    actions: list[str]
    outcome: str | None
    safe_id: uuid.UUID | None
    safe_name: str | None
    recipients: list[uuid.UUID]
    webhook_host: str | None
    webhook_version: int
    change_password: bool
    owner_id: uuid.UUID
    owner_name: str
    match_count: int
    last_matched_at: datetime | None
    last_problem: str | None


@dataclass(frozen=True)
class EventTaskDTO:
    id: uuid.UUID
    rule_id: uuid.UUID
    kind: str
    payload: dict[str, Any]
    attempts: int
