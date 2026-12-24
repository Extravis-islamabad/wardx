"""The company's own system for the second step of signing in."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import TZ, Base, utcnow


class SecondStepProvider(Base):
    __tablename__ = "second_step_provider"
    __table_args__ = {"schema": "iam"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(60))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    roles: Mapped[list[str]] = mapped_column(JSONB, default=list)
    send_name: Mapped[str] = mapped_column(String(10), default="username")
    servers: Mapped[list[str]] = mapped_column(JSONB, default=list)
    push_word: Mapped[str] = mapped_column(String(60), default="")
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=30)
    api_host: Mapped[str] = mapped_column(String(253), default="")
    client_id: Mapped[str] = mapped_column(String(60), default="")
    secret_version: Mapped[int] = mapped_column(Integer, default=0)
    last_problem: Mapped[str | None] = mapped_column(Text)
    last_problem_at: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZ, default=utcnow, onupdate=utcnow)
