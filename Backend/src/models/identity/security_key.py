"""Security keys and passkeys, and what they are being asked to sign."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, LargeBinary, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import TZ, Base, utcnow

_ID = UUID(as_uuid=True)


class SecurityKey(Base):
    __tablename__ = "security_keys"
    __table_args__ = {"schema": "iam"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(_ID, ForeignKey("iam.users.id"))
    name: Mapped[str] = mapped_column(String(80))
    host: Mapped[str] = mapped_column(String(253))
    credential: Mapped[bytes] = mapped_column(LargeBinary)
    credential_id: Mapped[bytes] = mapped_column(LargeBinary)
    sign_count: Mapped[int] = mapped_column(BigInteger, default=0)
    last_used_at: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)


class KeyChallenge(Base):
    __tablename__ = "key_challenges"
    __table_args__ = {"schema": "iam"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(_ID, ForeignKey("iam.users.id"))
    purpose: Mapped[str] = mapped_column(String(10))
    origin: Mapped[str] = mapped_column(String(300))
    state: Mapped[dict[str, Any]] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(TZ)
