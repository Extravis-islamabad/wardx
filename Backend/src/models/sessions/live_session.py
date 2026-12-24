"""Who watches a running session, and what they tell the person in it."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import TZ, Base, utcnow

_ID = UUID(as_uuid=True)


class SessionWatch(Base):
    __tablename__ = "session_watches"
    __table_args__ = {"schema": "access"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(_ID, ForeignKey("access.sessions.id"))
    user_id: Mapped[uuid.UUID] = mapped_column(_ID, ForeignKey("iam.users.id"))
    started_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)


class SessionMessage(Base):
    __tablename__ = "session_messages"
    __table_args__ = {"schema": "access"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(_ID, ForeignKey("access.sessions.id"))
    sent_by: Mapped[uuid.UUID] = mapped_column(_ID, ForeignKey("iam.users.id"))
    text: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    shown_at: Mapped[datetime | None] = mapped_column(TZ)
