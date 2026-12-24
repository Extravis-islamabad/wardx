"""Gateway session response shapes."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class SessionResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    username: str
    account_id: uuid.UUID | None
    account_username: str
    target_id: uuid.UUID | None
    target_name: str
    target_address: str
    protocol: str
    mode: str
    exec_command: str | None
    client_ip: str | None
    gateway_node: str | None
    status: str
    started_at: datetime
    ended_at: datetime | None
    close_reason: str | None
    terminate_requested_at: datetime | None
    has_recording: bool
    recording_sha256: str | None
    recording_bytes: int | None
    recording_encrypted: bool = False
    recording_incomplete: bool = False
    bytes_from_target: int
    commands_count: int
    blocked_count: int


class SessionCommandResponse(BaseModel):
    id: int
    occurred_at: datetime
    offset_seconds: float
    command: str
    verdict: str
    rule_id: uuid.UUID | None


class SessionTransferResponse(BaseModel):
    id: int
    occurred_at: datetime
    offset_seconds: float
    # paste | copy | upload | download
    action: str
    file_name: str | None
    size_bytes: int
    sha256: str | None
    completed: bool


class GatewayInfoResponse(BaseModel):
    host: str
    port: int
    login_format: str
    # Remote desktop sessions can be opened in the browser.
    desktop: bool
    # Web sites can be opened, signed in, in a browser on the server.
    web: bool
    # Remote desktops can be opened in an RDP client of one's own.
    rdp_client: bool
    # The gateway's SSH host key, so a client knows it before the first connection.
    host_key: str | None


class DesktopTicketResponse(BaseModel):
    ticket: str
    # What may cross this desktop: paste, copy, upload, download.
    transfers: list[str]
    file_max_bytes: int


class RdpClientResponse(BaseModel):
    """What goes into an .rdp file. The user name works once, within two minutes."""

    host: str
    port: int
    username: str


class HostKeyProbeResponse(BaseModel):
    target_id: uuid.UUID
    presented_fingerprint: str
    key_type: str
    pinned_fingerprint: str | None
    matches_pin: bool
    mismatch_at: datetime | None
    mismatch_fingerprint: str | None


class TlsCertProbeResponse(BaseModel):
    """The API-SSL certificate a target presents now (SHA-256 over DER), next to the pin."""

    target_id: uuid.UUID
    presented_fingerprint: str
    subject: str
    not_after: datetime | None
    pinned_fingerprint: str | None
    matches_pin: bool
    mismatch_at: datetime | None
    mismatch_fingerprint: str | None
