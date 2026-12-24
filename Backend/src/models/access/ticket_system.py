"""Ticket systems, and what still has to be written on their tickets."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import TZ, Base, utcnow

_ID = UUID(as_uuid=True)


class TicketSystem(Base):
    __tablename__ = "ticket_systems"
    __table_args__ = {"schema": "access"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20))
    url: Mapped[str] = mapped_column(String(500))
    username: Mapped[str] = mapped_column(String(255))
    secret_version: Mapped[int] = mapped_column(Integer, default=0)
    ca_pem: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    assigned_only: Mapped[bool] = mapped_column(Boolean, default=False)
    write_notes: Mapped[bool] = mapped_column(Boolean, default=True)
    forms: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    last_problem: Mapped[str | None] = mapped_column(Text)
    last_checked_at: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZ, default=utcnow, onupdate=utcnow)


class TicketNote(Base):
    __tablename__ = "ticket_notes"
    __table_args__ = {"schema": "access"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    system_id: Mapped[uuid.UUID] = mapped_column(_ID, ForeignKey("access.ticket_systems.id"))
    ticket: Mapped[str] = mapped_column(String(100))
    body: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
