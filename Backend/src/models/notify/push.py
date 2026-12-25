"""Phones and computers that show notifications, and the key they know this PAMX by."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import TZ, Base, utcnow

_ID = UUID(as_uuid=True)


class PushKey(Base):
    __tablename__ = "push_key"
    __table_args__ = {"schema": "notify"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    public_key: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)


class PushDevice(Base):
    __tablename__ = "push_devices"
    __table_args__ = {"schema": "notify"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(_ID, ForeignKey("iam.users.id"))
    name: Mapped[str] = mapped_column(String(100))
    endpoint: Mapped[str] = mapped_column(String(1000), unique=True)
    p256dh: Mapped[str] = mapped_column(String(100))
    auth: Mapped[str] = mapped_column(String(30))
    console_url: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    last_sent_at: Mapped[datetime | None] = mapped_column(TZ)
    last_problem: Mapped[str | None] = mapped_column(Text)
