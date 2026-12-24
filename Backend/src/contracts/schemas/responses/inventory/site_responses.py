"""Site response shapes."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SiteEngineResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    fingerprint: str
    online: bool
    connected_at: datetime | None
    last_seen_at: datetime | None
    remote_address: str | None


class SiteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    is_active: bool
    online: bool
    target_count: int
    engines: list[SiteEngineResponse]


class EngineSetupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    login: str
    host: str
    port: int
    known_host: str | None
