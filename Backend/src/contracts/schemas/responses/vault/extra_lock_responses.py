"""Response shapes of extra locks."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class LockPasswordResponse(BaseModel):
    # Whether the caller has set one.
    present: bool


class LockPersonResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    full_name: str | None


class ExtraLockResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    created_at: datetime
    # How many credentials are under it.
    credentials: int
    members: list[LockPersonResponse]
