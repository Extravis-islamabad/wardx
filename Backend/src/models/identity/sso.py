"""Identity providers people sign in through, and the sign-ins under way."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import TZ, Base, utcnow

_ID = UUID(as_uuid=True)


class SsoProvider(Base):
    __tablename__ = "sso_providers"
    __table_args__ = {"schema": "iam"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(10))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    console_url: Mapped[str] = mapped_column(String(500))
    issuer: Mapped[str] = mapped_column(String(500))
    client_id: Mapped[str | None] = mapped_column(String(255))
    secret_version: Mapped[int] = mapped_column(Integer, default=0)
    scopes: Mapped[str] = mapped_column(String(300))
    ca_pem: Mapped[str | None] = mapped_column(Text)
    sign_in_url: Mapped[str | None] = mapped_column(String(1000))
    certificates: Mapped[str | None] = mapped_column(Text)
    claim_username: Mapped[str] = mapped_column(String(200), default="")
    claim_email: Mapped[str] = mapped_column(String(200), default="")
    claim_name: Mapped[str] = mapped_column(String(200), default="")
    claim_groups: Mapped[str] = mapped_column(String(200), default="")
    role_mappings: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    default_role: Mapped[str | None] = mapped_column(String(20))
    link_existing: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_done: Mapped[bool] = mapped_column(Boolean, default=False)
    session_hours: Mapped[int] = mapped_column(Integer, default=12)
    last_problem: Mapped[str | None] = mapped_column(Text)
    last_problem_at: Mapped[datetime | None] = mapped_column(TZ)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZ, default=utcnow, onupdate=utcnow)


class SsoLink(Base):
    __tablename__ = "sso_links"
    __table_args__ = {"schema": "iam"}

    provider_id: Mapped[uuid.UUID] = mapped_column(
        _ID, ForeignKey("iam.sso_providers.id"), primary_key=True
    )
    subject: Mapped[str] = mapped_column(String(500), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(_ID, ForeignKey("iam.users.id"))
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)


class SsoSignIn(Base):
    __tablename__ = "sso_sign_ins"
    __table_args__ = {"schema": "iam"}

    id: Mapped[uuid.UUID] = mapped_column(_ID, primary_key=True, default=uuid.uuid4)
    provider_id: Mapped[uuid.UUID] = mapped_column(_ID, ForeignKey("iam.sso_providers.id"))
    state_hash: Mapped[str] = mapped_column(String(64))
    challenge: Mapped[str] = mapped_column(String(100))
    nonce: Mapped[str] = mapped_column(String(100))
    code_verifier: Mapped[str | None] = mapped_column(String(100))
    source_ip: Mapped[str | None] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(TZ)
    returned_at: Mapped[datetime | None] = mapped_column(TZ)
    code_hash: Mapped[str | None] = mapped_column(String(64))
    user_id: Mapped[uuid.UUID | None] = mapped_column(_ID, ForeignKey("iam.users.id"))
    problem: Mapped[str | None] = mapped_column(Text)


class GatewayPassword(Base):
    __tablename__ = "gateway_passwords"
    __table_args__ = {"schema": "iam"}

    password_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(_ID, ForeignKey("iam.users.id"))
    source_ip: Mapped[str | None] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(TZ)
