"""Ticket system response shapes. The password is never sent back."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class TicketSystemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    kind: str
    url: str
    username: str
    ca_pem: str | None
    enabled: bool
    assigned_only: bool
    write_notes: bool
    forms: list[dict[str, Any]]
    last_problem: str | None
    last_checked_at: datetime | None
    # How many folders ask it.
    folders: int


class TicketSystemOption(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    enabled: bool


class TicketLookupResponse(BaseModel):
    found: bool
    number: str | None = None
    state: str | None = None
    open: bool | None = None
    assignee: str | None = None
    summary: str | None = None
