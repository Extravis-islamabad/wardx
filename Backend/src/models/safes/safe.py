"""Safes: the containers privileged accounts live in, and who may do what with them."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, Integer, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import TZ, Base, utcnow


class Safe(Base):
    __tablename__ = "safes"
    __table_args__ = {"schema": "inventory"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(Text)
    # A personal folder's only member (migrations/039_personal_folders.sql).
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # The folder tree (migrations/027_folders.sql). The source is the safe whose members apply:
    # itself, or the nearest ancestor that does not inherit.
    parent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    inherit_permissions: Mapped[bool] = mapped_column(Boolean, default=False)
    permission_source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    # Every policy below is a copy of the parent's (policy_inheritance.py).
    inherit_policy: Mapped[bool] = mapped_column(Boolean, default=False)
    # Approval policy (section (b)); levels live in safe_approval_levels.
    approval_required: Mapped[bool] = mapped_column(Boolean, default=False)
    ticket_mode: Mapped[str] = mapped_column(String(10), default="off")
    ticket_pattern: Mapped[str | None] = mapped_column(String(200))
    ticket_system_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    approval_window_minutes: Mapped[int] = mapped_column(Integer, default=120)
    approval_multi_use: Mapped[bool] = mapped_column(Boolean, default=False)
    level_timeout_hours: Mapped[int] = mapped_column(Integer, default=24)
    # Rotation policy (docs/phase1/ROTATION.md section 7).
    rotate_after_use: Mapped[bool] = mapped_column(Boolean, default=False)
    rotation_interval_days: Mapped[int | None] = mapped_column(Integer)
    verify_interval_hours: Mapped[int] = mapped_column(Integer, default=24)
    auto_reconcile: Mapped[bool] = mapped_column(Boolean, default=False)
    maintenance_window: Mapped[dict | None] = mapped_column(JSONB)
    max_release_wait_minutes: Mapped[int] = mapped_column(Integer, default=240)
    # Credential provider (docs/phase1/CREDENTIAL_PROVIDER.md §3, §4).
    allow_app_fetch: Mapped[bool] = mapped_column(Boolean, default=False)
    app_cache_seconds: Mapped[int] = mapped_column(Integer, default=300)
    # What may cross its remote desktops (docs/phase1/REMOTE_DESKTOP.md).
    desktop_transfers: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    # Whether the keys typed there are kept in the recording.
    desktop_keys: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZ, default=utcnow, onupdate=utcnow)
