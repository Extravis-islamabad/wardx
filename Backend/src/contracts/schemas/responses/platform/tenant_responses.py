"""Company (tenant) response shapes."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class TenantResponse(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    state: Literal["provisioning", "active", "suspended"]
    # The company whose administrators manage this list.
    is_default: bool
    created_at: datetime


class SignInOptionsResponse(BaseModel):
    # More than one company: the sign-in form asks which.
    ask_company: bool
