"""Secret template response shapes."""

from __future__ import annotations

import uuid

from pydantic import BaseModel


class TemplateFieldResponse(BaseModel):
    key: str
    label: str
    # text | notes | url | number | choice
    kind: str
    secret: bool
    required: bool
    help: str | None
    options: list[str]


class TemplateResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    secret_type: str
    fields: list[TemplateFieldResponse]
    account_count: int
