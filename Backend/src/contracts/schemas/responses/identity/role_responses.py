"""Role response shapes."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel

from src.core.enums import Role


class RoleResponse(BaseModel):
    # Built-in roles have a key and no id; custom roles have an id and no key.
    id: uuid.UUID | None
    key: Role | None
    name: str
    description: str | None
    permissions: list[str]
    requires_mfa: bool
    user_count: int
    updated_at: datetime | None


class PermissionResponse(BaseModel):
    codename: str
    module: str
    label: str
    description: str
    requires: list[str]
