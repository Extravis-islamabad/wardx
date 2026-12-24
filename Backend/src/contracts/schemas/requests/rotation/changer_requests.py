"""Password changer request shapes."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

ChangerName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
# One typed line, or a text to look for: never a line break, which would type two lines.
Line = Annotated[str, StringConstraints(max_length=500, pattern=r"^[^\x00-\x1f\x7f]+$")]
# Spaces at its ends count: "username bob " is not "username bobby".
Text = Annotated[
    str,
    StringConstraints(
        max_length=200, pattern=r"^[^\x00-\x1f\x7f]*[^\s\x00-\x1f\x7f][^\x00-\x1f\x7f]*$"
    ),
]


class ScriptLineIn(BaseModel):
    send: Line
    # Typed once this shows; left out: at the prompt.
    wait: Text | None = None
    # The answer has to contain this, or the change stops.
    must_show: Text | None = None


class AccountsIn(BaseModel):
    """Discovery: the command that shows the accounts, and what one line of it looks like."""

    send: Line
    line: Text
    admin: Text | None = None


class ScriptIn(BaseModel):
    prompt_ends: str = Field(min_length=1, max_length=6, pattern=r"^[!-/:-@\[-`{-~]+$")
    setup: list[Line] = Field(default_factory=list, max_length=10)
    change: list[ScriptLineIn] = Field(default_factory=list, max_length=20)
    reset: list[ScriptLineIn] = Field(default_factory=list, max_length=20)
    save: list[ScriptLineIn] = Field(default_factory=list, max_length=10)
    errors: list[Text] = Field(default_factory=list, max_length=20)
    success: list[Text] = Field(default_factory=list, max_length=20)
    accounts: AccountsIn | None = None


class ChangerCreate(BaseModel):
    name: ChangerName
    description: str | None = Field(None, max_length=500)
    script: ScriptIn


class ChangerUpdate(BaseModel):
    name: ChangerName = Field(None)  # type: ignore[assignment]
    description: str | None = Field(None, max_length=500)
    script: ScriptIn = Field(None)  # type: ignore[assignment]
