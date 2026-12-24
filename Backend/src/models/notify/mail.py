"""The company's mail server, and who wants what by e-mail."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ARRAY, Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import TZ, Base, utcnow

_ID = UUID(as_uuid=True)


class MailServer(Base):
    __tablename__ = "mail_server"
    __table_args__ = {"schema": "notify"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    host: Mapped[str] = mapped_column(String(253))
    port: Mapped[int] = mapped_column(Integer)
    security: Mapped[str] = mapped_column(String(10))
    ca_pem: Mapped[str | None] = mapped_column(Text)
    username: Mapped[str] = mapped_column(String(255), default="")
    secret_version: Mapped[int] = mapped_column(Integer, default=0)
    from_address: Mapped[str] = mapped_column(String(255))
    from_name: Mapped[str] = mapped_column(String(80), default="PAMX")
    console_url: Mapped[str] = mapped_column(String(500))
    brief: Mapped[bool] = mapped_column(Boolean, default=False)
    last_sent_at: Mapped[datetime | None] = mapped_column(TZ)
    last_problem: Mapped[str | None] = mapped_column(Text)
    last_problem_at: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZ, default=utcnow, onupdate=utcnow)


class MailPreference(Base):
    __tablename__ = "mail_preferences"
    __table_args__ = {"schema": "notify"}

    user_id: Mapped[uuid.UUID] = mapped_column(_ID, ForeignKey("iam.users.id"), primary_key=True)
    without: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
