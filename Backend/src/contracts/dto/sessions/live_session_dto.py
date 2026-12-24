"""Sessions watched while they run."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field


@dataclass(frozen=True)
class LivePartDTO:
    """More of the recording, as far as the gateway has sent it."""

    data: bytes
    next: int  # where to go on from
    ended: bool
    more: bool = False  # there is more already; no need to wait


@dataclass(frozen=True)
class AttendedDTO:
    """What the gateway has to do in its running sessions."""

    watched: set[uuid.UUID] = field(default_factory=set)
    # (session, what to show), oldest first.
    messages: list[tuple[uuid.UUID, str]] = field(default_factory=list)
