"""Secret template DTOs."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class TemplateFieldDTO:
    # Stable: values are stored under it, whatever the label becomes.
    key: str
    label: str
    # FieldKind
    kind: str = "text"
    secret: bool = False
    required: bool = False
    help: str | None = None
    options: tuple[str, ...] = ()

    @classmethod
    def load(cls, raw: dict[str, Any]) -> TemplateFieldDTO:
        return cls(**{**raw, "options": tuple(raw.get("options") or ())})

    def dump(self) -> dict[str, Any]:
        return {**asdict(self), "options": list(self.options)}


@dataclass(frozen=True)
class SecretTemplateDTO:
    id: uuid.UUID
    name: str
    description: str | None
    secret_type: str
    fields: tuple[TemplateFieldDTO, ...]
    account_count: int = 0


@dataclass(frozen=True)
class RevealedFieldDTO:
    key: str
    label: str
    value: str
