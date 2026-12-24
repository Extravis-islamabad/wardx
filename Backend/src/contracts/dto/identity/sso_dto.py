"""Single sign-on DTOs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class SsoProviderDTO:
    id: uuid.UUID
    name: str
    kind: str
    enabled: bool
    console_url: str
    issuer: str
    client_id: str | None
    secret_version: int
    scopes: str
    ca_pem: str | None
    sign_in_url: str | None
    certificates: str | None
    claim_username: str
    claim_email: str
    claim_name: str
    claim_groups: str
    role_mappings: list[dict[str, Any]]
    default_role: str | None
    link_existing: bool
    mfa_done: bool
    session_hours: int
    last_problem: str | None
    last_problem_at: datetime | None
    updated_at: datetime
    # People who have signed in through it.
    people: int = 0

    @property
    def base(self) -> str:
        return f"{self.console_url}/api/v1/auth/sso"

    @property
    def return_url(self) -> str:
        """Where the provider sends the browser back to."""
        return f"{self.base}/{'callback' if self.kind == 'oidc' else 'acs'}"

    @property
    def entity_id(self) -> str:
        """What PAMX is called at a SAML provider."""
        return f"{self.base}/metadata"


@dataclass(frozen=True)
class SsoSignInDTO:
    id: uuid.UUID
    provider_id: uuid.UUID
    challenge: str
    nonce: str
    code_verifier: str | None
    user_id: uuid.UUID | None
    problem: str | None


@dataclass(frozen=True)
class SsoPersonDTO:
    """Who the provider says has signed in."""

    subject: str
    username: str
    email: str | None = None
    full_name: str | None = None
    groups: tuple[str, ...] = ()
