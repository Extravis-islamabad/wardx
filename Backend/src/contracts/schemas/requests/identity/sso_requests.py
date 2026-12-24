"""Single sign-on request shapes."""

from __future__ import annotations

import uuid
from typing import Annotated, Self

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from src.core.enums import Role, SsoKind

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=500)]
Claim = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
_URL_SAFE = r"^[A-Za-z0-9_-]+$"


class SsoRoleMapping(BaseModel):
    group: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    # One of the two.
    role: Role | None = None
    custom_role_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _one(self) -> Self:
        if (self.role is None) == (self.custom_role_id is None):
            raise ValueError("Give one role for each group")
        return self


class SsoProviderSave(BaseModel):
    name: Name
    kind: SsoKind
    enabled: bool = True
    console_url: Address
    # OIDC: the issuer. SAML: the provider's entity ID, which need not be an address.
    issuer: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    # OIDC only.
    client_id: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] | None = (
        None
    )
    # A new one, or left out to keep the one there is.
    client_secret: str | None = Field(None, min_length=1, max_length=2000)
    scopes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = (
        "openid profile email"
    )
    ca_pem: str | None = Field(None, max_length=50_000)
    # SAML only.
    sign_in_url: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None
    ) = None
    certificates: str | None = Field(None, max_length=50_000)
    claim_username: Claim = ""
    claim_email: Claim = ""
    claim_name: Claim = ""
    claim_groups: Claim = ""
    role_mappings: list[SsoRoleMapping] = Field(default_factory=list, max_length=200)
    default_role: Role | None = None
    link_existing: bool = False
    mfa_done: bool = False
    session_hours: int = Field(12, ge=1, le=168)

    @field_validator("client_id", "ca_pem", "sign_in_url", "certificates")
    @classmethod
    def _empty(cls, value: str | None) -> str | None:
        return value or None


class SsoMetadata(BaseModel):
    xml: str = Field(min_length=20, max_length=400_000)


class SsoStart(BaseModel):
    company: str | None = Field(None, max_length=40)
    # The SHA-256 of a secret that stays in the browser, base64url without padding.
    challenge: Annotated[str, StringConstraints(min_length=43, max_length=43, pattern=_URL_SAFE)]


class SsoFinish(BaseModel):
    code: str = Field(min_length=1, max_length=200)
    verifier: Annotated[str, StringConstraints(min_length=43, max_length=128, pattern=_URL_SAFE)]
