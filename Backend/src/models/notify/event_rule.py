"""Rules that act on audit events, and what they still have to do."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ARRAY, BigInteger, Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import TZ, Base, utcnow

_ID = UUID(as_uuid=True)


class EventRule(Base):
    __tablename__ = "event_rules"
    __table_args__ = {"schema": "notify"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    actions: Mapped[list[str]] = mapped_column(ARRAY(Text))
    outcome: Mapped[str | None] = mapped_column(String(10))
    safe_id: Mapped[uuid.UUID | None] = mapped_column(_ID, ForeignKey("inventory.safes.id"))
    recipients: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(_ID), default=list)
    webhook_host: Mapped[str | None] = mapped_column(String(255))
    webhook_version: Mapped[int] = mapped_column(Integer, default=0)
    change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    owner_id: Mapped[uuid.UUID] = mapped_column(_ID)
    match_count: Mapped[int] = mapped_column(BigInteger, default=0)
    last_matched_at: Mapped[datetime | None] = mapped_column(TZ)
    last_problem: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZ, default=utcnow, onupdate=utcnow)


class EventCursor(Base):
    __tablename__ = "event_cursor"
    __table_args__ = {"schema": "notify"}

    only_row: Mapped[bool] = mapped_column(Boolean, primary_key=True, default=True)
    last_seq: Mapped[int] = mapped_column(BigInteger)


class EventTask(Base):
    __tablename__ = "event_tasks"
    __table_args__ = {"schema": "notify"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    rule_id: Mapped[uuid.UUID] = mapped_column(_ID, ForeignKey("notify.event_rules.id"))
    kind: Mapped[str] = mapped_column(String(20))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
