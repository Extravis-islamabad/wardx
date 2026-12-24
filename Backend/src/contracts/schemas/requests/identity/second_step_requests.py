"""Request shapes for the company's own system for the second step."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from src.core.enums import Role

Text60 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]
Host = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=253)]


class SecondStepSave(BaseModel):
    kind: Literal["radius", "duo"]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]
    enabled: bool = True
    # Built-in roles by name and custom ones by ID; empty means everyone.
    roles: list[str] = Field(default_factory=list, max_length=100)
    send_name: Literal["username", "email"] = "username"
    servers: list[Host] = Field(default_factory=list, max_length=4)
    push_word: Text60 = ""
    timeout_seconds: int = Field(30, ge=3, le=60)
    api_host: Annotated[str, StringConstraints(strip_whitespace=True, max_length=253)] = ""
    client_id: Text60 = ""
    # A new one, or left out to keep the one there is.
    secret: str | None = Field(None, min_length=8, max_length=200)

    @field_validator("roles")
    @classmethod
    def _roles(cls, roles: list[str]) -> list[str]:
        for role in roles:
            if role not in set(Role):
                uuid.UUID(role)
        return roles

    @field_validator("name")
    @classmethod
    def _printable(cls, name: str) -> str:
        if not name.isprintable():
            raise ValueError("Leave out control characters")
        return name


class SecondStepTest(BaseModel):
    # Empty: ask the phone.
    code: Annotated[str, StringConstraints(strip_whitespace=True, max_length=64)] = ""
