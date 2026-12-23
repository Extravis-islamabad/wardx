"""Audit trail DTOs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class AuditEventDTO:
    seq: int
    id: uuid.UUID
    occurred_at: datetime
    actor_id: uuid.UUID | None
    actor_name: str | None
    action: str
    object_type: str | None
    object_id: uuid.UUID | None
    outcome: str
    source_ip: str | None
    details: dict[str, Any]
    prev_hash: str
    hash: str
    key_version: int | None = None
    safe_id: uuid.UUID | None = None
    # What the object is called now; not stored, and None once it is gone.
    object_name: str | None = None


@dataclass(frozen=True)
class AuditFilterDTO:
    action: str | None = None
    # Any of these actions.
    actions: frozenset[str] | None = None
    actor_id: uuid.UUID | None = None
    object_id: uuid.UUID | None = None
    since: datetime | None = None
    until: datetime | None = None
    # Any part of the actor's name, the action, the object type or the source address.
    search: str | None = None
    outcome: str | None = None
    # Leave out page and record views, so only changes and refusals remain.
    hide_views: bool = False
    # Events about this safe, its accounts, and their requests and check-outs.
    safe_id: uuid.UUID | None = None
