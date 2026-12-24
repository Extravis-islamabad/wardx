"""Site DTOs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class SiteEngineDTO:
    id: uuid.UUID
    site_id: uuid.UUID
    name: str
    public_key: str
    fingerprint: str
    online: bool
    connected_at: datetime | None
    last_seen_at: datetime | None
    remote_address: str | None


@dataclass(frozen=True)
class SiteDTO:
    id: uuid.UUID
    name: str
    description: str | None
    is_active: bool
    offline_since: datetime | None
    target_count: int
    engines: list[SiteEngineDTO]

    @property
    def online(self) -> bool:
        return self.is_active and any(e.online for e in self.engines)


@dataclass(frozen=True)
class EngineSetupDTO:
    """What the engine's machine needs to dial in."""

    login: str
    host: str
    port: int
    # A line for its known_hosts file; None until a gateway has started.
    known_host: str | None
