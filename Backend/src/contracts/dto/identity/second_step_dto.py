"""The company's own system for the second step of signing in."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class SecondStepProviderDTO:
    id: uuid.UUID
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
    secret_version: int
    last_problem: str | None
    last_problem_at: datetime | None

    @property
    def pushes(self) -> bool:
        """It can ask the person's phone, so that no code has to be typed."""
        return self.kind == "duo" or bool(self.push_word)


@dataclass(frozen=True)
class MoreDTO:
    """The system asks for something further (a RADIUS challenge)."""

    prompt: str
    # Opaque; goes back with the answer.
    state: str
