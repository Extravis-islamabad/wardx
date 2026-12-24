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
    # "app" and "key"; a recovery code always works.
    mfa_methods: list[str] = []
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
