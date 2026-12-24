"""Request shapes of the personal folder."""

from __future__ import annotations

from pydantic import BaseModel, Field


class PersonalEntryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    # Where it is used: a web address or a host. Kept as text, never connected to.
    address: str = Field("", max_length=255)
    username: str = Field(min_length=1, max_length=255)
    secret: str = Field(min_length=1, max_length=16384)
    description: str | None = Field(None, max_length=2000)


class PersonalEntryUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)
    address: str | None = Field(None, max_length=255)
    username: str | None = Field(None, min_length=1, max_length=255)
    secret: str | None = Field(None, min_length=1, max_length=16384)
    description: str | None = Field(None, max_length=2000)
