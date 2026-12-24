"""Log servers the audit trail is sent to."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class LogReceiverDTO:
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
    after_seq: int
    last_sent_at: datetime | None
    failing_since: datetime | None
    last_problem: str | None
    told: bool
    owner_id: uuid.UUID
    # Events it has not been sent yet.
    waiting: int = 0
