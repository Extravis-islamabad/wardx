"""Apps a person connected to PAMX (iam.connected_apps)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CHAR, Boolean, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import TZ, Base, utcnow


class ConnectedApp(Base):
    __tablename__ = "connected_apps"
    __table_args__ = {"schema": "iam"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("iam.users.id"))
    kind: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(100))
    token_version: Mapped[int] = mapped_column(Integer)
    mfa_proven: Mapped[bool] = mapped_column(Boolean)
    ends_at: Mapped[datetime | None] = mapped_column(TZ)
    code_hash: Mapped[str | None] = mapped_column(CHAR(64))
    challenge: Mapped[str | None] = mapped_column(String(100))
    code_expires_at: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(TZ)
    last_ip: Mapped[str | None] = mapped_column(String(64))
    ended_at: Mapped[datetime | None] = mapped_column(TZ)
