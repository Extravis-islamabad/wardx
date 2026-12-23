"""Sign-in network response shapes."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from src.core.enums import Role


class CoveredUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str


class SignInNetworkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    cidrs: list[str]
    roles: list[Role]
    custom_roles: list[uuid.UUID]
    users: list[CoveredUserResponse]
    updated_at: datetime


class SignInNetworksResponse(BaseModel):
    networks: list[SignInNetworkResponse]
    # Where PAMX sees this request coming from, to compare a range with.
    your_address: str | None
