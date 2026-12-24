"""Safe and safe-member response shapes."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class SafeResponse(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    is_active: bool
    account_count: int
    member_count: int
    # The caller's effective permissions on this safe.
    my_permissions: list[str]
    # For safes.manage holders: healthy | break_glass_only | unreachable (None otherwise,
    # and for inactive safes).
    health: str | None = None
    # Credential provider: apps may fetch from an approval-required safe only when on;
    # how long apps may cache what they fetch.
    allow_app_fetch: bool = False
    app_cache_seconds: int = 300
    # The folder tree. Members apply from permission_source_id (itself unless it inherits).
    parent_id: uuid.UUID | None = None
    inherit_permissions: bool = False
    inherit_policy: bool = False
    permission_source_id: uuid.UUID | None = None
    personal: bool = False
    created_at: datetime
    updated_at: datetime


class FolderResponse(BaseModel):
    id: uuid.UUID
    name: str
    # null at the top level, and when the caller cannot see the parent.
    parent_id: uuid.UUID | None
    inherit_permissions: bool
    inherit_policy: bool
    is_active: bool
    # Accounts directly in this folder.
    account_count: int
    # The caller's effective permissions on it.
    my_permissions: list[str]
    # Someone's own folder, or the folder that holds those.
    personal: bool = False


class SafeAppFetchResponse(BaseModel):
    safe_id: uuid.UUID
    approval_required: bool
    allow_app_fetch: bool
    app_cache_seconds: int


class SafeDesktopResponse(BaseModel):
    safe_id: uuid.UUID
    desktop_transfers: list[str]
    desktop_keys: bool
    # What this server is set up for.
    available: list[str]


class SafeMemberResponse(BaseModel):
    id: uuid.UUID
    safe_id: uuid.UUID
    principal_type: str
    principal_key: str
    display_name: str | None
    permissions: list[str]
    created_at: datetime
    updated_at: datetime


class SafeHealthResponse(BaseModel):
    safe_id: uuid.UUID
    name: str
    # healthy | break_glass_only (warning) | unreachable (critical)
    state: str
    severity: str | None
    user_members: int
    role_members: int
    group_members: int


class BreakGlassCoverageResponse(BaseModel):
    eligible_holders: int
    holders: int
    minimum: int
    # Fewer than ``minimum`` eligible holders: a single point of failure, or none at all.
    warning: bool
    message: str | None


class SafeHealthReportResponse(BaseModel):
    break_glass: BreakGlassCoverageResponse
    safes: list[SafeHealthResponse]


class DirectoryStatusResponse(BaseModel):
    enabled: bool
    reachable: bool | None
    unreachable: bool
    checked_at: datetime | None
    error: str | None
    # While unreachable: active safes nobody can reach once groups count as none.
    affected_safes: list[SafeHealthResponse]


class AttentionResponse(BaseModel):
    directory: DirectoryStatusResponse
    break_glass: BreakGlassCoverageResponse
    # Active safes that are not healthy, with severity.
    safes_needing_attention: list[SafeHealthResponse]


class ApprovalLevelResponse(BaseModel):
    position: int
    required_approvals: int
    approver_type: str
    # user levels: the user's id (for linking); group levels: the DN.
    approver_key: str | None
    # user levels: full name, else username.
    approver_name: str | None = None


class ApprovalPolicyResponse(BaseModel):
    safe_id: uuid.UUID
    approval_required: bool
    levels: list[ApprovalLevelResponse]
    ticket_mode: str
    ticket_pattern: str | None
    ticket_system_id: uuid.UUID | None
    approval_window_minutes: int
    approval_multi_use: bool
    level_timeout_hours: int
