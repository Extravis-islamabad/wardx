"""Custom role DTOs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class CustomRoleDTO:
    id: uuid.UUID
    name: str
    description: str | None
    permissions: frozenset[str]
    requires_mfa: bool
    created_at: datetime
    updated_at: datetime
    user_count: int = 0
