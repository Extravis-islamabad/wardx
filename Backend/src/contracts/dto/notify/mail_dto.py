"""Notifications by e-mail."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

# What people can do without, and the notifications each is about.
TO_DECIDE, MY_REQUESTS, REPORTS, EVENTS = "to_decide", "my_requests", "reports", "events"
TOPICS = (TO_DECIDE, MY_REQUESTS, REPORTS, EVENTS)


def topic_of(kind: str) -> str:
    if kind == "request.pending":
        return TO_DECIDE
    if kind.startswith("request."):
        return MY_REQUESTS
    return REPORTS if kind.startswith("report.") else EVENTS


@dataclass(frozen=True)
class MailServerDTO:
    id: uuid.UUID
    enabled: bool
    host: str
    port: int
    security: str
    ca_pem: str | None
    username: str
    secret_version: int
    from_address: str
    from_name: str
    console_url: str
    brief: bool
    last_sent_at: datetime | None
    last_problem: str | None
    last_problem_at: datetime | None


@dataclass(frozen=True)
class DueMailDTO:
    """What one person is to be told in one message."""

    user_id: uuid.UUID
    ids: list[uuid.UUID]
    # (title, body), oldest first; none when they have read it all in PAMX by now.
    notices: list[tuple[str, str | None]]
    attempts: int
