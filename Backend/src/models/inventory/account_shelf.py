"""A person's shelf: the accounts they starred and the ones they opened."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Integer
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import TZ, Base, utcnow


class AccountStar(Base):
    __tablename__ = "account_stars"
    __table_args__ = {"schema": "inventory"}

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)


class AccountOpen(Base):
    __tablename__ = "account_opens"
    __table_args__ = {"schema": "inventory"}

    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    account_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    open_count: Mapped[int] = mapped_column(Integer, default=1)
    last_opened_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
