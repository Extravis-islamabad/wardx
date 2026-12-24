"""Discovery: scans, what they found, and the rules that act on it."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ARRAY, Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import TZ, Base, utcnow

_ID = UUID(as_uuid=True)


class DiscoverySource(Base):
    __tablename__ = "sources"
    __table_args__ = {"schema": "discovery"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(10))
    cidrs: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    ports: Mapped[list[int]] = mapped_column(ARRAY(Integer), default=list)
    account_id: Mapped[uuid.UUID | None] = mapped_column(_ID, ForeignKey("inventory.accounts.id"))
    # Kind 'network': the site the ranges are in; None: PAMX's own network.
    site_id: Mapped[uuid.UUID | None] = mapped_column(_ID)
    interval_hours: Mapped[int | None] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(_ID)
    # When the scheduler starts it next, and since when it has been running.
    due_at: Mapped[datetime | None] = mapped_column(TZ)
    started_at: Mapped[datetime | None] = mapped_column(TZ)
    last_run_at: Mapped[datetime | None] = mapped_column(TZ)
    last_ok: Mapped[bool | None] = mapped_column(Boolean)
    last_detail: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZ, default=utcnow, onupdate=utcnow)


class DiscoveryFinding(Base):
    __tablename__ = "findings"
    __table_args__ = {"schema": "discovery"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    source_id: Mapped[uuid.UUID] = mapped_column(_ID, ForeignKey("discovery.sources.id"))
    kind: Mapped[str] = mapped_column(String(10))
    address: Mapped[str] = mapped_column(String(255))
    port: Mapped[int] = mapped_column(Integer)
    platform: Mapped[str] = mapped_column(String(40))
    protocol: Mapped[str] = mapped_column(String(10))
    username: Mapped[str] = mapped_column(String(255), default="")
    privileged: Mapped[bool] = mapped_column(Boolean, default=False)
    detail: Mapped[str | None] = mapped_column(Text)
    target_id: Mapped[uuid.UUID | None] = mapped_column(_ID, ForeignKey("inventory.targets.id"))
    status: Mapped[str] = mapped_column(String(10), default="new")
    first_seen_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)


class DiscoveryRule(Base):
    __tablename__ = "rules"
    __table_args__ = {"schema": "discovery"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    position: Mapped[int] = mapped_column(Integer, default=0)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    kind: Mapped[str] = mapped_column(String(10))
    platform: Mapped[str | None] = mapped_column(String(40))
    pattern: Mapped[str] = mapped_column(String(255), default="*")
    privileged_only: Mapped[bool] = mapped_column(Boolean, default=False)
    action: Mapped[str] = mapped_column(String(10))
    safe_id: Mapped[uuid.UUID | None] = mapped_column(_ID, ForeignKey("inventory.safes.id"))
    owner_id: Mapped[uuid.UUID] = mapped_column(_ID)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZ, default=utcnow, onupdate=utcnow)
