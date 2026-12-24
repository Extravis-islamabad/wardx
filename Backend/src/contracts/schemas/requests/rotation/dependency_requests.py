"""Request shapes of account dependencies."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class UseIn(BaseModel):
    kind: Literal["service", "task", "app_pool"]
    # A service's short name, a task's full path (\Folder\Name) or a pool's name.
    name: str = Field(min_length=1, max_length=400)


class DependenciesFind(BaseModel):
    # The Windows computer, and an administrator account on it to sign in with.
    target_id: uuid.UUID
    via_account_id: uuid.UUID


class DependenciesAdd(DependenciesFind):
    uses: list[UseIn] = Field(min_length=1, max_length=200)
    # Restart running services so that they use the new password at once.
    restart: bool = True


class DependencyUpdate(BaseModel):
    restart: bool
