"""Sign-in and MFA response shapes."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class TokenPairResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class LoginResultResponse(BaseModel):
    """Either tokens, or ``mfa_required`` with a short-lived ``mfa_token`` for /auth/mfa/verify."""

    access_token: str | None = None
    refresh_token: str | None = None
    token_type: str = "bearer"
    expires_in: int | None = None
    mfa_required: bool = False
    mfa_token: str | None = None
    # "app", "key", and "push" and "passcode" of the system in ``mfa_provider``. Whoever has one
    # of the first two can use a recovery code as well.
    mfa_methods: list[str] = []
    # What the company's own system for this is called, and what it asks for next.
    mfa_provider: str | None = None
    mfa_prompt: str | None = None
    # Signed in, but the role requires MFA: only enrolment is allowed until it is on.
    mfa_enrollment_required: bool = False


class MfaSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str


class MfaRecoveryCodesResponse(BaseModel):
    recovery_codes: list[str]
    # Fresh tokens: turning MFA on signs out sessions that never proved it.
    tokens: TokenPairResponse | None = None


class MfaStatusResponse(BaseModel):
    # Two-step sign-in is on: with an app, security keys, or both.
    enabled: bool
    app: bool
    pending: bool
    required: bool
    recovery_codes_left: int
    # The company's own system for the second step, if it is there for this person.
    provider: str | None = None


class SecurityKeyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    host: str
    created_at: datetime
    last_used_at: datetime | None


class KeyAskResponse(BaseModel):
    """``options`` go to the browser's navigator.credentials as they are."""

    challenge_id: uuid.UUID
    options: dict[str, Any]
