"""Notifications on people's own devices."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class PushDeviceDTO:
    id: uuid.UUID
    user_id: uuid.UUID
    name: str
    endpoint: str = field(repr=False)  # whoever has it can write to the device
    p256dh: str = field(repr=False)
    auth: str = field(repr=False)
    console_url: str
    created_at: datetime
    last_sent_at: datetime | None
    last_problem: str | None


@dataclass(frozen=True)
class DuePushDTO:
    id: uuid.UUID
    user_id: uuid.UUID
    kind: str
    title: str
    body: str | None
    object_type: str | None
    # False: read in PAMX by now, or too old to disturb anybody with.
    wanted: bool
    attempts: int
