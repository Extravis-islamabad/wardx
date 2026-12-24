"""Files kept with an account."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class AccountFileResponse(BaseModel):
    id: uuid.UUID
    name: str
    size: int
    sha256: str
    uploaded_by: str | None
    created_at: datetime
