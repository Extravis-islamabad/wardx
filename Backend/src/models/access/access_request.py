"""Requests to use an account that needs approval."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.models.base import TZ, Base, utcnow
from src.models.identity.user import User
from src.models.inventory.account import Account


class AccessRequest(Base):
    __tablename__ = "requests"
    __table_args__ = {"schema": "access"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory.accounts.id", ondelete="CASCADE")
    )
    requester_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("iam.users.id"))
    reason: Mapped[str] = mapped_column(Text)
    ticket_ref: Mapped[str | None] = mapped_column(String(100))
    # Where the ticket was looked up; None if only its format was checked.
    ticket_system_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    duration_minutes: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("iam.users.id")
    )
    decided_at: Mapped[datetime | None] = mapped_column(TZ)
    decision_note: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    current_level: Mapped[int] = mapped_column(Integer, default=1)
    level_started_at: Mapped[datetime | None] = mapped_column(TZ)
    # The safe's policy when the request was made (levels, window, multi-use, timeout).
    policy: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    approved_at: Mapped[datetime | None] = mapped_column(TZ)
    uses: Mapped[int] = mapped_column(Integer, default=0)

    account: Mapped[Account] = relationship(lazy="joined", innerjoin=True)
    requester: Mapped[User] = relationship(
        foreign_keys=[requester_id], lazy="joined", innerjoin=True
    )
    decider: Mapped[User | None] = relationship(foreign_keys=[decided_by], lazy="joined")
