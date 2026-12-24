"""MFA DTOs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class UserMfaDTO:
    user_id: uuid.UUID
    secret_version: int
    # Has a second step of their own: an app, security keys, or both.
    enabled: bool
    # An authenticator app is part of it.
    totp_on: bool
    last_used_step: int | None
    enrolled_at: datetime | None


@dataclass(frozen=True)
class MfaStatusDTO:
    enabled: bool
    app: bool
    pending: bool
    required: bool
    recovery_codes_left: int
    # The company's own system, if it is there for this person.
    provider: str | None


@dataclass(frozen=True)
class SecurityKeyDTO:
    id: uuid.UUID
    name: str
    host: str
    credential: bytes
    credential_id: bytes
    created_at: datetime
    last_used_at: datetime | None


@dataclass(frozen=True)
class KeyAskDTO:
    """What the browser has a key sign (WebAuthn's options, as JSON)."""

    challenge_id: uuid.UUID
    options: dict[str, Any]
