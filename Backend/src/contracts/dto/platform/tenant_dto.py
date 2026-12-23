"""Company (tenant) DTOs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from src.core.tenant import TenantContext

PROVISIONING = "provisioning"
ACTIVE = "active"
SUSPENDED = "suspended"


@dataclass(frozen=True)
class TenantDTO:
    id: uuid.UUID
    code: str
    name: str
    database_name: str | None
    state: str
    created_at: datetime

    @property
    def is_active(self) -> bool:
        return self.state == ACTIVE

    def context(self) -> TenantContext:
        return TenantContext(tenant_id=self.id, slug=self.code, database=self.database_name)
