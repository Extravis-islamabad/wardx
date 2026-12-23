"""Event rule request shapes."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Pattern = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=80, pattern=r"^[a-z0-9_.*]+$")
]


class EventRuleSave(BaseModel):
    name: Name
    enabled: bool = True
    # Audit actions, * for any text: secret.reveal, session.*
    actions: list[Pattern] = Field(min_length=1, max_length=50)
    outcome: Literal["success", "failure"] | None = None
    safe_id: uuid.UUID | None = None
    recipients: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    # A new address, "" for none, or left out to keep the one there is.
    webhook_url: str | None = Field(None, max_length=2000)
    change_password: bool = False
