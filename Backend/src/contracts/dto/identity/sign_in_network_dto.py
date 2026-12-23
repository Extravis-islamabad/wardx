"""Sign-in network DTOs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class CoveredUserDTO:
    id: uuid.UUID
    username: str


@dataclass(frozen=True)
class SignInNetworkDTO:
    id: uuid.UUID
    name: str
    description: str | None
    cidrs: list[str]
    roles: list[str]
    custom_roles: list[uuid.UUID]
    users: list[CoveredUserDTO]
    updated_at: datetime
