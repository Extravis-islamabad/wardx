"""Extra locks, who can open them, and people's own key pairs for that."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import TZ, Base, utcnow

_ID = UUID(as_uuid=True)


class LockKey(Base):
    __tablename__ = "lock_keys"
    __table_args__ = {"schema": "vault"}

    user_id: Mapped[uuid.UUID] = mapped_column(_ID, ForeignKey("iam.users.id"), primary_key=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    secret_version: Mapped[int] = mapped_column(Integer)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)


class ExtraLock(Base):
    __tablename__ = "extra_locks"
    __table_args__ = {"schema": "vault"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    created_by: Mapped[uuid.UUID | None] = mapped_column(_ID, ForeignKey("iam.users.id"))
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)


class ExtraLockMember(Base):
    __tablename__ = "extra_lock_members"
    __table_args__ = {"schema": "vault"}

    lock_id: Mapped[uuid.UUID] = mapped_column(
        _ID, ForeignKey("vault.extra_locks.id"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        _ID, ForeignKey("vault.lock_keys.user_id"), primary_key=True
    )
    sealed_key: Mapped[bytes] = mapped_column(LargeBinary)
    added_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
