"""Site request shapes."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class SiteSave(BaseModel):
    name: Name
    description: str | None = Field(None, max_length=1000)
    # Off: its engines are turned away, and nothing in the site is reached.
    is_active: bool = True


class EngineAdd(BaseModel):
    name: Name
    # The .pub file ssh-keygen made on the engine's machine.
    public_key: str = Field(min_length=20, max_length=5000)
