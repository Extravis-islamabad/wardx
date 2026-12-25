"""Devices, hosts, databases and consoles that privileged accounts live on."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ARRAY, Boolean, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.models.base import TZ, Base, utcnow
from src.models.inventory.password_changer import PasswordChanger


class Target(Base):
    __tablename__ = "targets"
    __table_args__ = {"schema": "inventory"}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255))
    address: Mapped[str] = mapped_column(String(255))
    platform: Mapped[str] = mapped_column(String(40))
    protocol: Mapped[str] = mapped_column(String(10))
    port: Mapped[int] = mapped_column(Integer)
    description: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    external_ref: Mapped[str | None] = mapped_column(String(255))
    # Someone's personal entry (migrations/039_personal_folders.sql), hidden from the inventory.
    owner_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # The network it is on (migrations/041_sites.sql); None: PAMX reaches it directly.
    site_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    # Platform "generic": the password changer an administrator wrote for it.
    changer_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("inventory.password_changers.id")
    )
    changer: Mapped[PasswordChanger | None] = relationship(lazy="raise")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    ssh_host_key: Mapped[str | None] = mapped_column(Text)
    ssh_host_key_fingerprint: Mapped[str | None] = mapped_column(String(128))
    ssh_host_key_learned_at: Mapped[datetime | None] = mapped_column(TZ)
    # Rotation (docs/phase1/ROTATION.md): the per-target switch, off by default, and
    # device-specific policy caps.
    rotation_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    policy_overrides: Mapped[dict] = mapped_column(JSONB, default=dict)
    # Set when the device presented another host key: rotation and verify are blocked
    # until an administrator re-learns the key.
    host_key_mismatch_at: Mapped[datetime | None] = mapped_column(TZ)
    host_key_mismatch_fingerprint: Mapped[str | None] = mapped_column(String(128))
    # Management API (MikroTik API-SSL): port (None = platform default) and whether it is
    # TLS; a cleartext-only API is never used for rotation.
    api_port: Mapped[int | None] = mapped_column(Integer)
    api_tls: Mapped[bool] = mapped_column(Boolean, default=True)
    # Oracle: the service name. SAP: the client.
    database: Mapped[str | None] = mapped_column(String(128))
    # The pinned API-SSL certificate and its SHA-256 (DER) fingerprint, and a recorded
    # mismatch, which blocks rotation and verify until a certificate is accepted again.
    tls_cert_pem: Mapped[str | None] = mapped_column(Text)
    tls_cert_fingerprint: Mapped[str | None] = mapped_column(String(128))
    tls_cert_learned_at: Mapped[datetime | None] = mapped_column(TZ)
    tls_cert_mismatch_at: Mapped[datetime | None] = mapped_column(TZ)
    tls_cert_mismatch_fingerprint: Mapped[str | None] = mapped_column(String(128))
    # Web sites: path, username_field, password_field, submit_button, hosts.
    web_login: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(TZ, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(TZ, default=utcnow, onupdate=utcnow)
