"""Log servers the audit trail is sent to."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import TZ, Base, utcnow

_ID = UUID(as_uuid=True)


class LogReceiver(Base):
    __tablename__ = "log_receivers"
    __table_args__ = {"schema": "notify"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(80))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    host: Mapped[str] = mapped_column(String(253))
    port: Mapped[int] = mapped_column(Integer)
    transport: Mapped[str] = mapped_column(String(5))
    format: Mapped[str] = mapped_column(String(5))
    counted: Mapped[bool] = mapped_column(Boolean, default=False)
    ca_pem: Mapped[str | None] = mapped_column(Text)
    with_views: Mapped[bool] = mapped_column(Boolean, default=False)
    after_seq: Mapped[int] = mapped_column(BigInteger)
    next_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    last_sent_at: Mapped[datetime | None] = mapped_column(TZ)
    failing_since: Mapped[datetime | None] = mapped_column(TZ)
    last_problem: Mapped[str | None] = mapped_column(Text)
    told: Mapped[bool] = mapped_column(Boolean, default=False)
    owner_id: Mapped[uuid.UUID] = mapped_column(_ID)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZ, default=utcnow, onupdate=utcnow)
