"""Single sign-on response shapes."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from src.core.enums import Role, SsoKind


class SsoRoleMappingResponse(BaseModel):
    group: str
    role: Role | None = None
    custom_role_id: uuid.UUID | None = None


class SsoProviderResponse(BaseModel):
    """Everything but the client secret, which is never shown again."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    kind: SsoKind
    enabled: bool
    console_url: str
    issuer: str
    client_id: str | None
    scopes: str
    ca_pem: str | None
    sign_in_url: str | None
    certificates: str | None
    claim_username: str
    claim_email: str
    claim_name: str
    claim_groups: str
    role_mappings: list[SsoRoleMappingResponse]
    default_role: Role | None
    link_existing: bool
    mfa_done: bool
    session_hours: int
    last_problem: str | None
    last_problem_at: datetime | None
    updated_at: datetime
    people: int


class SsoMetadataResponse(BaseModel):
    issuer: str
    sign_in_url: str
    certificates: str


class SsoTestResponse(BaseModel):
    message: str


class SsoOption(BaseModel):
    """One button on the sign-in page."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str


class SsoStartResponse(BaseModel):
    url: str


class GatewayPasswordResponse(BaseModel):
    password: str
    expires_at: datetime
