"""Ticket system request shapes."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from src.core.enums import TicketSystemKind

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
# Names of forms and fields: part of a query, so without its quotes and separators.
Field_ = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=120, pattern=r"^[^'\"(),\\]+$"
    ),
]
Prefix = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=20, pattern=r"^[A-Za-z0-9_-]+$")
]


class TicketForm(BaseModel):
    prefix: Prefix
    form: Field_
    number_field: Field_
    status_field: Field_
    assignee_field: Field_ | None = None
    closed: list[Annotated[str, StringConstraints(max_length=80)]] = Field(max_length=30)
    log_form: Field_


class TicketSystemSave(BaseModel):
    name: Name
    kind: TicketSystemKind
    url: str = Field(min_length=8, max_length=500)
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    # A new one, or left out to keep the one there is.
    password: str | None = Field(None, min_length=1, max_length=1000)
    ca_pem: str | None = Field(None, max_length=50_000)
    enabled: bool = True
    assigned_only: bool = False
    write_notes: bool = True
    # Remedy only; empty: BMC's own form names.
    forms: list[TicketForm] = Field(default_factory=list, max_length=20)


class TicketLookup(BaseModel):
    ticket: str = Field(min_length=1, max_length=100)
