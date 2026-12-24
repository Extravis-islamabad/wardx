"""Each clipboard text or file that crossed a remote desktop session."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import TZ, Base


class SessionTransfer(Base):
    __tablename__ = "session_transfers"
    __table_args__ = {"schema": "access"}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    session_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("access.sessions.id", ondelete="CASCADE")
    )
    occurred_at: Mapped[datetime] = mapped_column(TZ)
    offset_seconds: Mapped[float] = mapped_column(Float)
    action: Mapped[str] = mapped_column(String(10))
    file_name: Mapped[str | None] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str | None] = mapped_column(String(64))
    completed: Mapped[bool] = mapped_column(Boolean)
