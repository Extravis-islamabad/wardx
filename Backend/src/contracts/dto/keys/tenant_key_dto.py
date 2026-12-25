"""Tenant key DTOs. Carry the wrapped form only; plaintext keys never leave the service."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class TenantKeyDTO:
    id: uuid.UUID
    tenant_id: uuid.UUID
    purpose: str
    version: int
    state: str
    kek_id: str
    wrapped_key: bytes | None
    wrap_nonce: bytes | None
    created_at: datetime


@dataclass(frozen=True)
class MasterKeyDTO:
    in_hsm: bool
    problem: str | None  # why it cannot be used just now
    fips: bool = False


@dataclass(frozen=True)
class KeyStatusDTO:
    """One of the company's keys, as the console shows it. No key material."""

    purpose: str
    version: int | None  # None: not needed yet, so not made
    created_at: datetime | None
    older_versions: int
    # Secrets still under an older key; the re-wrap job moves them.
    waiting: int
    # Versions still wrapped by a master key that is being replaced.
    master_waiting: int
