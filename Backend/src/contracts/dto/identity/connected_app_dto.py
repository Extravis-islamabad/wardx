"""Apps a person connected to PAMX."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class ConnectedAppDTO:
    id: uuid.UUID
    user_id: uuid.UUID
    kind: str
    name: str
    token_version: int
    mfa_proven: bool
    ends_at: datetime | None
    challenge: str | None
    created_at: datetime
    last_used_at: datetime | None
    last_ip: str | None
