"""Company (tenant) request shapes."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

from src.contracts.schemas.requests.identity.user_requests import check_password_strength

TenantName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
# Typed at every sign-in, so short and plain.
TenantCode = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        min_length=2,
        max_length=40,
        pattern=r"^[a-z0-9]([a-z0-9-]*[a-z0-9])$",
    ),
]


class TenantCreate(BaseModel):
    code: TenantCode
    name: TenantName
    admin_username: str = Field(min_length=3, max_length=150, pattern=r"^[A-Za-z0-9._@-]+$")
    admin_password: str = Field(max_length=1024)

    _strength = field_validator("admin_password")(check_password_strength)


class TenantUpdate(BaseModel):
    name: TenantName | None = None
    suspended: bool | None = None
