"""Discovery request shapes."""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from src.core.enums import Platform

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Port = Annotated[int, Field(ge=1, le=65535)]


class SourceSave(BaseModel):
    name: Name
    kind: Literal["network", "accounts"]
    cidrs: list[str] = Field(default_factory=list, max_length=50)
    ports: list[Port] = Field(default_factory=list, max_length=20)
    account_id: uuid.UUID | None = None
    # Kind 'network': the site the ranges are in; None: PAMX's own network.
    site_id: uuid.UUID | None = None
    # Without one, the source runs only when asked to.
    interval_hours: int | None = Field(None, ge=1, le=8760)
    enabled: bool = True


class RuleSave(BaseModel):
    name: Name
    position: int = Field(0, ge=0, le=10_000)
    enabled: bool = True
    kind: Literal["target", "account"]
    platform: Platform | None = None
    # Shell-style, on the user name (accounts) or address (systems): svc-*, 10.1.*
    pattern: str = Field("*", min_length=1, max_length=255)
    privileged_only: bool = False
    action: Literal["import", "ignore"]
    safe_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _folder(self) -> RuleSave:
        if self.kind == "account" and self.action == "import":
            if self.safe_id is None:
                raise ValueError("Choose the folder accounts are imported into")
        else:
            self.safe_id = None
        return self


class FindingsImport(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    # Accounts only: the folder they go into.
    safe_id: uuid.UUID | None = None


class FindingsStatus(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    status: Literal["new", "ignored"]
