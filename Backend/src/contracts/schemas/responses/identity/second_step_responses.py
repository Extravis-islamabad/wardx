"""Response shapes for the company's own system for the second step."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SecondStepResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kind: str
    name: str
    enabled: bool
    roles: list[str]
    send_name: str
    servers: list[str]
    push_word: str
    timeout_seconds: int
    api_host: str
    client_id: str
    last_problem: str | None
    last_problem_at: datetime | None


class SecondStepTestResponse(BaseModel):
    message: str
