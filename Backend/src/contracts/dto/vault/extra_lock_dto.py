"""Extra locks."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class AccountLockDTO:
    """The lock on a credential."""

    id: uuid.UUID
    name: str
    public_key: bytes = field(repr=False)


@dataclass(frozen=True)
class LockKeyDTO:
    user_id: uuid.UUID
    public_key: bytes = field(repr=False)
    secret_version: int
    failed_attempts: int
    locked_until: datetime | None


@dataclass(frozen=True)
class LockPersonDTO:
    id: uuid.UUID
    username: str
    full_name: str | None


@dataclass(frozen=True)
class ExtraLockDTO:
    id: uuid.UUID
    name: str
    description: str | None
    created_at: datetime
    credentials: int
    members: tuple[LockPersonDTO, ...]
