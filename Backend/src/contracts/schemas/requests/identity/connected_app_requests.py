"""Connecting an app to PAMX."""

from __future__ import annotations

from pydantic import BaseModel, Field

from src.core.app_scope import AppKind


class AppConnect(BaseModel):
    kind: AppKind
    name: str = Field(min_length=1, max_length=100, pattern=r"^[^\x00-\x1f]+$")
    # The SHA-256 of the app's secret, base64url without padding (PKCE).
    challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    redirect: str = Field(max_length=300)


class AppCollect(BaseModel):
    code: str = Field(min_length=1, max_length=200)
    verifier: str = Field(min_length=43, max_length=128)
