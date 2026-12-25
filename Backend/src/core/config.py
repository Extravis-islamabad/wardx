"""Settings, read from WARDX_* environment variables (and .env)."""

from __future__ import annotations

import base64
import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

from src.core.enums import Protocol, Transfer

# Development-only keys are generated here on first start; never used in production.
DEV_STATE_DIR = Path(".wardx")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="WARDX_", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    app_role: Literal["api", "api_only", "scheduler", "gateway"] = "api"
    database_url: str = "postgresql+asyncpg://wardx:wardx@localhost:5432/wardx"
    db_pool_size: int = 10

    jwt_secret: str = ""
    jwt_access_minutes: int = 15
    jwt_refresh_days: int = 7

    vault_kek: str = ""
    vault_kek_retired: str = ""
    # Where the master key is: here (vault_kek), or in an HSM (docs/phase1/HSM.md). With the
    # HSM's settings given, what either made can be read; this decides which makes new ones.
    master_key: Literal["file", "hsm"] = "file"
    hsm_module: str = ""  # the vendor's PKCS#11 library
    hsm_token: str = ""
    hsm_key: str = ""
    hsm_pin: str = ""
    hsm_pin_file: str = ""
    # Last audit seq allowed to be an unkeyed (pre-HMAC) legacy event. 0 = none, the
    # right value for every new install. Kept outside the database on purpose: a
    # database superuser must not be able to widen it. Development pins it once
    # in .wardx/audit-legacy-max-seq.
    audit_legacy_max_seq: int = 0
    # A screen someone keeps open counts as one view until they leave it for this long.
    audit_view_window_seconds: int = 300

    bootstrap_admin_username: str = "admin"
    bootstrap_admin_password: str = ""

    cors_origins: list[str] = ["http://localhost:3741"]

    # The browser extensions that may be connected: PAMX's own for Chrome and Edge, and for
    # Firefox (docs/phase1/CONNECTED_APPS.md). One published under another id is added here.
    extension_ids: list[str] = [
        "ldbfnojlgegdjmahgdlhcnlpiaenploh",
        "943cfc8b17a73a481e9ca80fcfd891aaf2d56f1b",
    ]

    # Roles that must enrol in MFA before using anything else, e.g. ["admin","approver"].
    mfa_required_roles: list[str] = []
    mfa_token_minutes: int = 5

    # Only FIPS-approved algorithms (docs/phase1/FIPS.md). Set by the image that can do it.
    fips_mode: bool = False

    login_max_failures: int = 5
    login_lockout_minutes: int = 15
    # How long a pending request waits for a decision, and how long an approval
    # stays usable before the check-out must start.
    request_window_minutes: int = 240
    # Directory groups older than this are re-read before safe permissions use them.
    group_cache_minutes: int = 15
    # After a failed directory contact, groups fail closed without retrying for this long
    # (so an outage does not add a connect timeout to every request).
    directory_retry_seconds: int = 60
    expiry_sweep_seconds: int = 30

    # ── Session gateway (APP_ROLE=gateway) ──
    gateway_listen_host: str = "0.0.0.0"  # noqa: S104 - a gateway listens for users
    gateway_port: int = 2222
    # Shown to users in the "how to connect" hint.
    gateway_public_host: str = "localhost"
    # Required in production; development generates .wardx/gateway_host_key.
    gateway_host_key_file: str = ""
    gateway_node: str = ""
    recording_dir: str = "recordings"
    target_connect_timeout_seconds: int = 15
    # How often a gateway checks for kill requests and expired check-outs.
    gateway_watch_seconds: float = 2.0

    # ── Remote desktop in the browser (docs/phase1/REMOTE_DESKTOP.md) ──
    # Where guacd listens. Empty: remote desktop is off. guacd receives the passwords, in
    # the clear, so it belongs on a private network with the gateway and nowhere else.
    guacd_host: str = ""
    guacd_port: int = 4822
    # The browser service of the web launcher (docs/phase1/WEB_LAUNCHER.md). Empty: off. It is
    # also handed passwords in the clear: the same private network rule.
    browser_host: str = ""
    browser_port: int = 4823
    # The gateway's WebSocket listener; the web server forwards browsers to it.
    desktop_port: int = 8742
    desktop_max_sessions: int = 15
    # RDP clients of people's own (docs/phase1/REMOTE_DESKTOP.md). 0: off. Users connect to it.
    rdp_port: int = 0
    rdp_public_port: int = 0  # the port users reach it on, if another
    # PEM with the certificate and its key; without one, a self-signed one is made.
    rdp_cert_file: str = ""
    # A session ends when its recording reaches this size: replays are read into memory.
    desktop_recording_max_mb: int = 256
    # Files to and from a desktop pass through here, one folder per session, removed after it.
    # guacd has to see it at the same path, as the same user. Empty: no file transfer.
    desktop_files_dir: str = ""
    desktop_file_max_mb: int = 200  # one upload
    # A session ends when its folder grows beyond this: the target writes to it too.
    desktop_files_max_mb: int = 1024

    # ── Sites and their engines (docs/phase1/SITES.md) ──
    # Where the other processes reach the gateway's relay, which leads into the sites. Empty:
    # only the gateway itself does. With several gateways, all of them, separated by commas
    # (host or host:port). A private network only: never publish the port.
    relay_host: str = ""
    relay_port: int = 8743

    # ── Rotation (docs/phase1/ROTATION.md) ──
    # The global safety switch: nothing is rotated, verified or reconciled while off,
    # whatever the targets say. Each target also needs rotation_allowed.
    rotation_enabled: bool = False
    # Every rotation only connects and verifies, changing nothing.
    rotation_dry_run: bool = False
    rotation_workers: int = 4
    rotation_tick_seconds: int = 15
    rotation_lease_seconds: int = 600
    rotation_jitter_seconds: int = 300
    rotation_connect_timeout_seconds: float = 15
    rotation_command_timeout_seconds: float = 20

    # ── Credential provider (docs/phase1/CREDENTIAL_PROVIDER.md) ──
    # Reverse proxies whose X-Forwarded-For is believed (CIDRs). Empty: the connection's
    # own address is always the source IP.
    trusted_proxies: list[str] = []
    # Failed token attempts allowed per minute, per client_id and per source IP.
    provider_token_failures_per_minute: int = 10

    # ── High availability and DR (docs/phase1/HA_DR.md) ──
    # This node's name in leadership records and /health/cluster (default: host:pid).
    node_name: str = ""
    # How often a scheduler node tries for (or confirms) leadership.
    leader_interval_seconds: float = 5.0
    # How often the leader checks replication (degraded sync, DR lag).
    cluster_check_seconds: int = 15
    # A synchronous standby is part of this install: alert while none is attached.
    ha_expect_sync_standby: bool = False
    # DR site (§6.1). Off: no DR-lag rotation pause, no dr_lag_warning, no DR alert.
    dr_site_configured: bool = False
    dr_replica_name: str = ""
    dr_max_lag_seconds: int = 60
    # Gateway heartbeats; a node silent for gateway_lost_seconds is lost (§5).
    gateway_heartbeat_seconds: float = 5.0
    gateway_lost_seconds: int = 30
    # Optional: the SHA256 fingerprint every gateway node's host key must have.
    gateway_host_key_fingerprint: str = ""
    # Load balancers in front of the gateway's SSH and RDP ports (CIDRs). They must send a
    # PROXY header, which tells the user's own address (src/gateway/balancer.py).
    load_balancers: list[str] = []
    # Recordings (§5, §5.1): "local" filesystem store or an S3-compatible "s3" store.
    recording_store: Literal["local", "s3"] = "local"
    recording_store_dir: str = ""  # local store; default <recording_dir>/store
    recording_flush_seconds: float = 5.0
    s3_endpoint: str = ""
    s3_bucket: str = "wardx-recordings"
    s3_region: str = ""
    s3_secure: bool = True
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_secret_key_file: str = ""

    def node(self) -> str:
        import socket

        return self.node_name or f"{socket.gethostname()}:{os.getpid()}"

    @property
    def screen_protocols(self) -> frozenset[str]:
        """What the browser can open a live screen of; both kinds are drawn by guacd."""
        if not self.guacd_host:
            return frozenset()
        return frozenset({Protocol.RDP, Protocol.HTTPS} if self.browser_host else {Protocol.RDP})

    @property
    def rdp_door(self) -> int:
        """The port people's own RDP clients connect to; 0 while that is off."""
        return (self.rdp_public_port or self.rdp_port) if self.guacd_host else 0

    @property
    def desktop_transfers(self) -> frozenset[str]:
        """What can cross a remote desktop on this server; each folder allows some of it."""
        if not self.guacd_host:
            return frozenset()
        clipboard = {Transfer.PASTE, Transfer.COPY}
        files = {Transfer.UPLOAD, Transfer.DOWNLOAD} if self.desktop_files_dir else set()
        return frozenset(clipboard | files)

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    def runs_api(self) -> bool:
        return self.app_role in ("api", "api_only")

    def runs_scheduler(self) -> bool:
        return self.app_role in ("api", "scheduler")


def _dev_secret_file(name: str, nbytes: int) -> str:
    """Read or create a base64 secret under .wardx/ (mode 0600)."""
    DEV_STATE_DIR.mkdir(mode=0o700, exist_ok=True)
    path = DEV_STATE_DIR / name
    if not path.exists():
        value = base64.b64encode(secrets.token_bytes(nbytes)).decode()
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(value)
    return path.read_text().strip()


def resolve_jwt_secret(settings: Settings) -> str:
    if settings.jwt_secret:
        if len(settings.jwt_secret) < 32:
            raise RuntimeError("WARDX_JWT_SECRET must be at least 32 characters")
        return settings.jwt_secret
    if settings.is_production:
        raise RuntimeError("WARDX_JWT_SECRET is required in production")
    return _dev_secret_file("jwt.key", 48)


def resolve_gateway_host_key_file(settings: Settings) -> Path:
    if settings.gateway_host_key_file:
        return Path(settings.gateway_host_key_file)
    if settings.is_production:
        raise RuntimeError("WARDX_GATEWAY_HOST_KEY_FILE is required in production")
    return DEV_STATE_DIR / "gateway_host_key"


def resolve_vault_kek(settings: Settings) -> str:
    if settings.vault_kek:
        return settings.vault_kek
    if settings.is_production:
        raise RuntimeError("WARDX_VAULT_KEK is required in production")
    return _dev_secret_file("kek.key", 32)


def resolve_hsm_pin(settings: Settings) -> str:
    if settings.hsm_pin_file:
        return Path(settings.hsm_pin_file).read_text().strip()
    return settings.hsm_pin


AUDIT_LEGACY_FILE = "audit-legacy-max-seq"


def resolve_audit_legacy_max_seq(settings: Settings) -> int:
    if settings.audit_legacy_max_seq:
        return settings.audit_legacy_max_seq
    path = DEV_STATE_DIR / AUDIT_LEGACY_FILE
    if settings.environment == "development" and path.exists():
        return int(path.read_text().strip() or 0)
    return 0


def pin_dev_audit_legacy_max_seq(settings: Settings, last_unkeyed_seq: int) -> None:
    """Development only: record, once, where this database's legacy audit segment ends."""
    path = DEV_STATE_DIR / AUDIT_LEGACY_FILE
    if settings.environment != "development" or settings.audit_legacy_max_seq or path.exists():
        return
    DEV_STATE_DIR.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(f"{last_unkeyed_seq}\n")


@lru_cache
def get_settings() -> Settings:
    return Settings()
