"""Password changers an administrator writes (ROTATION.md §19)."""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class ScriptLine:
    """Once ``wait`` shows (None: the prompt), type ``send``; the answer has to contain
    ``must_show``. ``{username}``, ``{current}`` and ``{new}`` are filled in."""

    send: str
    wait: str | None = None
    must_show: str | None = None


@dataclass(frozen=True)
class AccountsStep:
    """How discovery lists the system's accounts: ``send`` shows them, one per line that looks
    like ``line``, where ``{username}`` is the name and ``{any}`` any other word. A line with
    ``admin`` in it is a privileged account."""

    send: str
    line: str
    admin: str | None = None


@dataclass(frozen=True)
class ChangerScript:
    # The characters the device's prompt can end with.
    prompt_ends: str
    # Typed after every sign-in, for example to switch paging off.
    setup: tuple[str, ...] = ()
    # The account changes its own password.
    change: tuple[ScriptLine, ...] = ()
    # Another administrator of the device sets it.
    reset: tuple[ScriptLine, ...] = ()
    # Makes it survive a restart.
    save: tuple[ScriptLine, ...] = ()
    # An answer with one of these is a refusal.
    errors: tuple[str, ...] = ()
    # When given, one of these has to show, or the change counts as unclear.
    success: tuple[str, ...] = ()
    accounts: AccountsStep | None = None

    @classmethod
    def load(cls, raw: dict[str, Any]) -> ChangerScript:
        lines = {
            part: tuple(ScriptLine(**line) for line in raw.get(part) or ())
            for part in ("change", "reset", "save")
        }
        texts = {part: tuple(raw.get(part) or ()) for part in ("setup", "errors", "success")}
        listing = AccountsStep(**raw["accounts"]) if raw.get("accounts") else None
        return cls(prompt_ends=raw["prompt_ends"], **lines, **texts, accounts=listing)

    def dump(self) -> dict[str, Any]:
        return {k: list(v) if isinstance(v, tuple) else v for k, v in asdict(self).items()}


@dataclass(frozen=True)
class PasswordChangerDTO:
    id: uuid.UUID
    name: str
    description: str | None
    script: ChangerScript
    target_count: int = 0
