"""Custom role request shapes."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

RoleName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]


class RoleCreate(BaseModel):
    name: RoleName
    description: str | None = Field(None, max_length=500)
    permissions: list[str] = Field(min_length=1, max_length=100)
    requires_mfa: bool = False


class RoleUpdate(BaseModel):
    name: RoleName = Field(None)  # type: ignore[assignment]
    description: str | None = Field(None, max_length=500)
    permissions: list[str] = Field(None, min_length=1, max_length=100)  # type: ignore[assignment]
    requires_mfa: bool = Field(None)  # type: ignore[assignment]
