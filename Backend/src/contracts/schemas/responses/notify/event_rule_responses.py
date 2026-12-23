"""Event rule response shapes. The web address is never sent back, only its host."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class EventRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    enabled: bool
    actions: list[str]
    outcome: str | None
    safe_id: uuid.UUID | None
    safe_name: str | None
    recipients: list[uuid.UUID]
    webhook_host: str | None
    change_password: bool
    owner_name: str
    match_count: int
    last_matched_at: datetime | None
    last_problem: str | None


class WebhookTestResponse(BaseModel):
    ok: bool
    problem: str | None
