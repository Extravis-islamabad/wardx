"""Sign-in, password change and MFA request shapes."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Self

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from src.contracts.schemas.requests.identity.user_requests import check_password_strength


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=1, max_length=1024)
    # The company's code; empty for the default one.
    company: str | None = Field(None, max_length=40)


class RefreshRequest(BaseModel):
    refresh_token: str


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=1024)
    new_password: str = Field(max_length=1024)

    _strength = field_validator("new_password")(check_password_strength)


class KeyAnswerBody(BaseModel):
    """What a security key signed, as the browser's ``toJSON()`` gives it."""

    challenge_id: uuid.UUID
    response: dict[str, Any]


class MfaProofBody(BaseModel):
    """A code from the app or a recovery code, or a security key's answer."""

    code: str | None = Field(None, min_length=6, max_length=20)
    key: KeyAnswerBody | None = None


class MfaProof(MfaProofBody):
    @model_validator(mode="after")
    def _one(self) -> Self:
        if (self.code is None) == (self.key is None):
            raise ValueError("Give a code or a security key's answer")
        return self


class MfaVerifyRequest(BaseModel):
    """One of the three. ``push``: have the company's system ask the person's phone."""

    mfa_token: str
    # Answers to what a RADIUS server asks need not look like a code.
    code: str | None = Field(None, min_length=1, max_length=128)
    key: KeyAnswerBody | None = None
    push: bool = False

    @model_validator(mode="after")
    def _one(self) -> Self:
        if (self.code is not None) + (self.key is not None) + self.push != 1:
            raise ValueError("Give a code, a security key's answer or push")
        return self


class MfaToken(BaseModel):
    mfa_token: str


class MfaCode(BaseModel):
    code: str = Field(min_length=6, max_length=20)


class SecurityKeyAdd(KeyAnswerBody):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
