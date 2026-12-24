"""Mail response shapes."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class MailServerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    enabled: bool
    host: str
    port: int
    security: str
    ca_pem: str | None
    username: str
    from_address: str
    from_name: str
    console_url: str
    brief: bool
    last_sent_at: datetime | None
    last_problem: str | None
    last_problem_at: datetime | None


class MailWishesResponse(BaseModel):
    # Where to; null while they are not mailed at all.
    address: str | None
    to_decide: bool
    my_requests: bool
    reports: bool
    events: bool
