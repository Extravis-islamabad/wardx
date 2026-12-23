"""Secret template request shapes."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from src.core.enums import FieldKind, SecretType

TemplateName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class TemplateFieldIn(BaseModel):
    # Left out for a new field; an existing field keeps its key when its label changes.
    key: str | None = Field(None, max_length=60)
    label: Label
    kind: FieldKind = FieldKind.TEXT
    secret: bool = False
    required: bool = False
    help: str | None = Field(None, max_length=200)
    options: list[Label] = Field(default_factory=list, max_length=50)


class TemplateCreate(BaseModel):
    name: TemplateName
    description: str | None = Field(None, max_length=500)
    secret_type: SecretType = SecretType.PASSWORD
    fields: list[TemplateFieldIn] = Field(default_factory=list, max_length=30)


class TemplateUpdate(BaseModel):
    name: TemplateName = Field(None)  # type: ignore[assignment]
    description: str | None = Field(None, max_length=500)
    secret_type: SecretType = Field(None)  # type: ignore[assignment]
    fields: list[TemplateFieldIn] = Field(None, max_length=30)  # type: ignore[assignment]
