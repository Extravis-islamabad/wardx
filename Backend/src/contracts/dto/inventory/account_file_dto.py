"""Files kept with an account."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class AccountFileDTO:
    id: uuid.UUID
    account_id: uuid.UUID
    name: str
    size: int
    sha256: str
    uploaded_by: str | None
    created_at: datetime
