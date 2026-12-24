"""Apps a person connected to PAMX."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AppCodeResponse(BaseModel):
    code: str


class ConnectedAppResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: str
    name: str
    created_at: datetime
    last_used_at: datetime | None
    last_ip: str | None
    ends_at: datetime | None
