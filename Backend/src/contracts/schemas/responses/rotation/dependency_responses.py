"""Response shapes of account dependencies."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class DependencyResponse(BaseModel):
    id: uuid.UUID
    target_id: uuid.UUID
    target_name: str
    # Who PAMX signs in as there; null when that account was deleted.
    via_account_id: uuid.UUID | None
    via_username: str | None
    kind: str
    name: str
    restart: bool
    # up_to_date | waiting | failed (three attempts)
    status: str
    detail: str | None
    updated_at: datetime | None


class UseResponse(BaseModel):
    kind: str
    name: str


class FoundUsesResponse(BaseModel):
    found: list[UseResponse]
    # Kinds that could not be read there.
    unread: list[str]
