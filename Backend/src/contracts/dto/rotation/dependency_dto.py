"""Dependencies: what runs as an account and holds its password."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

MAX_ATTEMPTS = 3

UP_TO_DATE = "up_to_date"
WAITING = "waiting"
FAILED = "failed"


@dataclass(frozen=True)
class DependencyDTO:
    id: uuid.UUID
    account_id: uuid.UUID
    target_id: uuid.UUID
    target_name: str
    via_account_id: uuid.UUID | None
    via_username: str | None
    kind: str
    name: str
    restart: bool
    applied_version: int
    tried_version: int
    attempts: int
    needs_start: bool
    detail: str | None
    updated_at: datetime | None
    # The account's current secret version.
    secret_version: int

    @property
    def tried(self) -> int:
        """Attempts at giving it the current password."""
        return self.attempts if self.tried_version == self.secret_version else 0

    @property
    def status(self) -> str:
        if self.applied_version == self.secret_version:
            return UP_TO_DATE
        return FAILED if self.tried >= MAX_ATTEMPTS else WAITING

    @property
    def label(self) -> str:
        return f"{self.kind.replace('_', ' ')} {self.name} on {self.target_name}"


@dataclass(frozen=True)
class FoundUsesDTO:
    # (kind, name) of each, and which kinds could not be read.
    found: tuple[tuple[str, str], ...]
    unread: tuple[str, ...]
