"""Privileged account DTOs."""

from __future__ import annotations

import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime

from src.contracts.dto.inventory.template_dto import SecretTemplateDTO
from src.contracts.dto.vault.extra_lock_dto import AccountLockDTO


@dataclass(frozen=True)
class TargetBriefDTO:
    id: uuid.UUID
    name: str
    address: str
    platform: str
    protocol: str
    port: int
    # Someone's personal entry (personal_folder_service.py).
    personal: bool = False


@dataclass(frozen=True)
class SafeBriefDTO:
    id: uuid.UUID
    name: str


@dataclass(frozen=True)
class AccountDTO:
    id: uuid.UUID
    target: TargetBriefDTO
    safe: SafeBriefDTO
    username: str
    secret_type: str
    description: str | None
    secret_version: int
    secret_updated_at: datetime | None
    # From the safe's policy (approval_required); the account column is retired.
    requires_approval: bool
    exclusive_checkout: bool
    max_checkout_minutes: int
    rotation_interval_days: int | None
    password_length: int
    last_rotated_at: datetime | None
    last_rotation_status: str | None
    created_at: datetime
    active_checkouts: int = 0
    rotate_after_use: bool = False
    reconcile_account_id: uuid.UUID | None = None
    sync_status: str = "unknown"
    last_verified_at: datetime | None = None
    last_verify_method: str | None = None
    rotation_status: str = "idle"
    risk_flags: tuple[str, ...] = ()
    template: SecretTemplateDTO | None = None
    # Template fields: plain values, and the keys of the secret ones that hold a value.
    field_values: Mapping[str, str] = field(default_factory=dict)
    secret_fields: tuple[str, ...] = ()
    fields_version: int = 0
    extra_lock: AccountLockDTO | None = None

    @property
    def target_id(self) -> uuid.UUID:
        return self.target.id

    @property
    def safe_id(self) -> uuid.UUID:
        return self.safe.id

    @property
    def has_secret(self) -> bool:
        return self.secret_version > 0


@dataclass(frozen=True)
class AccountFilterDTO:
    target_id: uuid.UUID | None = None
    search: str | None = None
    safe_id: uuid.UUID | None = None
    # Only accounts in these safes (the caller's listable safes); None = no restriction.
    safe_ids: frozenset[uuid.UUID] | None = None
    # With safe_id: the folders below it too.
    include_subfolders: bool = False
    # One of viewer_id's own cuts of the list (AccountShelf).
    shelf: str | None = None
    viewer_id: uuid.UUID | None = None
