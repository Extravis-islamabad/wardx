"""Ticket system DTOs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class TicketSystemDTO:
    id: uuid.UUID
    name: str
    kind: str
    url: str
    username: str
    secret_version: int
    ca_pem: str | None
    enabled: bool
    assigned_only: bool
    write_notes: bool
    forms: list[dict[str, Any]]
    last_problem: str | None
    last_checked_at: datetime | None
    folders: int = 0


@dataclass(frozen=True)
class TicketNoteDTO:
    id: uuid.UUID
    system_id: uuid.UUID
    ticket: str
    body: str
    attempts: int


@dataclass(frozen=True)
class Ticket:
    """A ticket as its system describes it."""

    number: str
    # What the system calls its state.
    state: str
    open: bool
    # Sign-in name or e-mail address; None: assigned to nobody.
    assignee: str | None
    summary: str
    # Where notes about it go, in the system's own terms.
    record: str
