"""Password changer response shapes."""

from __future__ import annotations

import uuid

from pydantic import BaseModel


class ScriptLineResponse(BaseModel):
    send: str
    wait: str | None
    must_show: str | None


class AccountsResponse(BaseModel):
    send: str
    line: str
    admin: str | None


class ScriptResponse(BaseModel):
    prompt_ends: str
    setup: list[str]
    change: list[ScriptLineResponse]
    reset: list[ScriptLineResponse]
    save: list[ScriptLineResponse]
    errors: list[str]
    success: list[str]
    accounts: AccountsResponse | None = None


class ChangerResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    script: ScriptResponse
    target_count: int
