"""Encryption key response shapes. Versions and dates only, never key material."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class KeyStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    purpose: str
    version: int | None
    created_at: datetime | None
    older_versions: int
    waiting: int
    master_waiting: int
