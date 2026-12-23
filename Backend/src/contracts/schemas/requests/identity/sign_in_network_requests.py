"""Sign-in network request shapes."""

from __future__ import annotations

import uuid
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from src.core.enums import Role

NetworkName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
Cidr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=64)]


class SignInNetworkSave(BaseModel):
    name: NetworkName
    description: str | None = Field(None, max_length=500)
    # Addresses (10.1.2.3) or ranges (10.1.0.0/16, 2001:db8::/32).
    cidrs: list[Cidr] = Field(min_length=1, max_length=200)
    roles: list[Role] = Field(default_factory=list)
    custom_roles: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    users: list[uuid.UUID] = Field(default_factory=list, max_length=500)
