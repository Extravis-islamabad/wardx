"""Request shapes of notifications on people's own devices."""

from __future__ import annotations

from pydantic import BaseModel, Field


class PushDeviceAdd(BaseModel):
    """What the browser's PushManager gives, and where the console was open."""

    name: str = Field(min_length=1, max_length=100)
    endpoint: str = Field(min_length=1, max_length=1000)
    p256dh: str = Field(min_length=1, max_length=100)
    auth: str = Field(min_length=1, max_length=30)
    console_url: str = Field(min_length=1, max_length=300)
