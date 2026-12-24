"""Log server response shapes."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class LogReceiverResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    enabled: bool
    host: str
    port: int
    transport: str
    format: str
    counted: bool
    ca_pem: str | None
    with_views: bool
    last_sent_at: datetime | None
    failing_since: datetime | None
    last_problem: str | None
    waiting: int


class LogReceiverTestResponse(BaseModel):
    ok: bool
    problem: str | None
