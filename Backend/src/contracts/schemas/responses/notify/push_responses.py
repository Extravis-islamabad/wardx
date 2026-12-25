"""Response shapes of notifications on people's own devices."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class PushKeyResponse(BaseModel):
    public_key: str


class PushDeviceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    created_at: datetime
    last_sent_at: datetime | None
    last_problem: str | None
