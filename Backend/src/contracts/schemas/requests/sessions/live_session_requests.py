"""Live session request shapes."""

from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class SessionMessageSend(BaseModel):
    text: str = Field(max_length=500)

    @field_validator("text")
    @classmethod
    def _one_plain_line(cls, value: str) -> str:
        """It is written to a terminal: nothing in it may steer that."""
        line = " ".join("".join(c if c.isprintable() else " " for c in value).split())
        if not line:
            raise ValueError("must not be empty")
        return line
