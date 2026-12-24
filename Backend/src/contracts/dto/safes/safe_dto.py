"""Safe and safe-member DTOs."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime

from src.core.enums import PERSONAL_ROOT_ID


@dataclass(frozen=True)
class SafeDTO:
    id: uuid.UUID
    name: str
    description: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    account_count: int = 0
    member_count: int = 0
    # Credential provider settings (docs/phase1/CREDENTIAL_PROVIDER.md §3, §4).
    allow_app_fetch: bool = False
    app_cache_seconds: int = 300
    approval_required: bool = False
    # The folder tree: whose members apply (itself unless it inherits its parent's).
    parent_id: uuid.UUID | None = None
    inherit_permissions: bool = False
    permission_source_id: uuid.UUID | None = None
    inherit_policy: bool = False
    owner_id: uuid.UUID | None = None
    # What may cross its remote desktops: any of Transfer.
    desktop_transfers: tuple[str, ...] = ()
    # The keys typed there are kept in the recording.
    desktop_keys: bool = False

    @property
    def is_personal(self) -> bool:
        """Someone's own folder, or the one that holds them all: its place, name, members and
        contents are fixed (personal_folder_service.py)."""
        return self.owner_id is not None or self.id == PERSONAL_ROOT_ID

    def app_fetch_view(self) -> dict:
        return {
            "allow_app_fetch": self.allow_app_fetch,
            "app_cache_seconds": self.app_cache_seconds,
        }


@dataclass(frozen=True)
class SafeMemberDTO:
    id: uuid.UUID
    safe_id: uuid.UUID
    principal_type: str
    principal_key: str
    permissions: tuple[str, ...]
    created_at: datetime
    updated_at: datetime
    # For user members: the user's name, for display.
    display_name: str | None = None

    def audit_view(self) -> dict:
        return {
            "principal_type": self.principal_type,
            "principal_key": self.principal_key,
            "permissions": sorted(self.permissions),
        }


@dataclass(frozen=True)
class PrincipalsDTO:
    """Who someone is, for evaluating safe membership."""

    user_id: uuid.UUID | None
    role: str
    groups: frozenset[str] = field(default_factory=frozenset)
    # False when directory groups could not be verified (directory unreachable).
    groups_verified: bool = True


@dataclass(frozen=True)
class SafeFilterDTO:
    search: str | None = None
    # None = every safe (safes.manage); otherwise only these.
    ids: frozenset[uuid.UUID] | None = None
