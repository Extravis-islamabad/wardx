"""Discovery DTOs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class FoundDTO:
    """One thing a scan saw: a system that answers, or (with a username) an account."""

    address: str
    port: int
    platform: str
    protocol: str
    username: str = ""
    privileged: bool = False
    detail: str | None = None


@dataclass(frozen=True)
class SourceDTO:
    id: uuid.UUID
    name: str
    kind: str
    cidrs: list[str]
    ports: list[int]
    account_id: uuid.UUID | None
    # "root on app-01", for kind 'accounts'.
    account_label: str | None
    interval_hours: int | None
    enabled: bool
    owner_id: uuid.UUID
    owner_name: str
    due_at: datetime | None
    started_at: datetime | None
    last_run_at: datetime | None
    last_ok: bool | None
    last_detail: str | None
    new_count: int
    site_id: uuid.UUID | None = None


@dataclass(frozen=True)
class FindingDTO:
    id: uuid.UUID
    source_id: uuid.UUID
    source_name: str
    # The account the source logs in with: offered as the reconcile account of what it found.
    source_account_id: uuid.UUID | None
    kind: str
    address: str
    port: int
    platform: str
    protocol: str
    username: str
    privileged: bool
    detail: str | None
    target_id: uuid.UUID | None
    target_name: str | None
    status: str
    first_seen_at: datetime
    last_seen_at: datetime
    # The source has run since and did not see it again.
    gone: bool


@dataclass(frozen=True)
class FindingFilterDTO:
    status: str | None = None
    kind: str | None = None
    source_id: uuid.UUID | None = None
    search: str | None = None


@dataclass(frozen=True)
class RuleDTO:
    id: uuid.UUID
    name: str
    position: int
    enabled: bool
    kind: str
    platform: str | None
    pattern: str
    privileged_only: bool
    action: str
    safe_id: uuid.UUID | None
    safe_name: str | None
    owner_id: uuid.UUID
    owner_name: str
