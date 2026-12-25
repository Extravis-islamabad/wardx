"""The SSH listener users connect to (APP_ROLE=gateway)."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import os
import signal
import socket
import uuid
from pathlib import Path

import asyncssh
import structlog

from src.contracts.dto.identity.second_step_dto import MoreDTO
from src.core.config import Settings, resolve_gateway_host_key_file
from src.core.context import Actor
from src.core.fips import ssh_algorithms
from src.core.tenant import TenantContext
from src.errors.exceptions import AppError
from src.gateway.balancer import BalancedServer
from src.gateway.bridge import Bridge, alert
from src.gateway.broker import Broker, CloseOrder, GatewayDenied
from src.gateway.desktop import DesktopSession
from src.gateway.desktop_listener import DesktopListener
from src.gateway.engines import Admitted, EngineGate, is_engine
from src.gateway.naming import GatewayLogin, parse_login
from src.gateway.rdp.listener import RdpListener
from src.gateway.recording_writer import RecordingWriter, upload_leftover_spools
from src.gateway.relay import Relay
from src.gateway.shared_folder import clear_leftovers
from src.services.platform.tenant_registry import registry
from src.services.session_recordings.recording_objects import salvage
from src.storage.object_store import build_object_store
from src.transport.ssh import openssh_public

logger = structlog.get_logger(__name__)

# Failed authentication attempts per connection before it is dropped (sshd default is 6).
MAX_AUTH_TRIES = 3
_STOP_SECONDS = 3


def load_host_key(path: Path) -> asyncssh.SSHKey:
    if not path.exists():
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        key = asyncssh.generate_private_key("ssh-ed25519")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(key.export_private_key())
        logger.info("gateway_host_key_generated", path=str(path))
    return asyncssh.read_private_key(path)


class _Listener(asyncssh.SSHServer):
    """One instance per incoming connection: password auth against PAMX users."""

    def __init__(self, gateway: Gateway, address: str | None = None) -> None:
        self.gateway = gateway
        self._address = address  # behind a load balancer: the user's own
        self.conn: asyncssh.SSHServerConnection | None = None
        # Of the company this person signs in to, known once a login name is.
        self.broker = gateway.broker
        # Keyboard-interactive is two rounds when MFA is on: password, then code.
        self._stage = "password"
        self._pending: tuple[GatewayLogin, Actor] | None = None
        # Where a RADIUS challenge is at.
        self._asked: str | None = None
        self._failures = 0
        self._username = ""
        # An engine whose key was found; signed in only once the SSH layer has checked it.
        self._engine: Admitted | None = None

    def connection_made(self, conn: asyncssh.SSHServerConnection) -> None:
        self.conn = conn
        if self._address:
            conn.set_extra_info(peername=(self._address, 0))

    def connection_lost(self, exc: Exception | None) -> None:
        if self._engine is not None:
            self.gateway.engines.left(self._engine)

    def begin_auth(self, username: str) -> bool:
        self._username, self._engine = username, None
        return True

    # ── Engines of sites: a key, and nothing but ``-R`` ──

    def public_key_auth_supported(self) -> bool:
        return is_engine(self._username)

    async def validate_public_key(self, username: str, key: asyncssh.SSHKey) -> bool:
        if not is_engine(username):
            return False
        self._engine = await self.gateway.engines.admit(username, key, self.conn)
        return self._engine is not None or self._reject()

    def server_requested(self, listen_host: str, listen_port: int):
        if self._engine is None or not is_engine(self.conn.get_extra_info("username")):
            return False
        return self.gateway.engines.listen(self._engine, listen_host, listen_port)

    def _source_ip(self) -> str | None:
        peer = self.conn.get_extra_info("peername")
        return peer[0] if peer else None

    async def _check_password(
        self, username: str, password: str
    ) -> tuple[GatewayLogin, Actor] | None:
        try:
            login = parse_login(username)
        except ValueError:
            return None
        self.broker, user = await self.gateway.broker_for(login)
        try:
            actor = await self.broker.authenticate(user, password, self._source_ip())
        except AppError:
            return None
        return login, actor

    def _reject(self) -> bool:
        """Count a failed attempt; drop the connection after MAX_AUTH_TRIES, like sshd."""
        self._failures += 1
        if self._failures >= MAX_AUTH_TRIES:
            self.conn.disconnect(
                asyncssh.DISC_NO_MORE_AUTH_METHODS_AVAILABLE, "Too many authentication failures"
            )
        return False

    def _accept(self, login: GatewayLogin, actor: Actor) -> bool:
        self.conn.set_extra_info(wardx_login=login, wardx_actor=actor, wardx_broker=self.broker)
        return True

    # ── Password: for users without MFA ──

    def password_auth_supported(self) -> bool:
        return True

    async def validate_password(self, username: str, password: str) -> bool:
        checked = await self._check_password(username, password)
        if checked is None:
            return self._reject()
        if await self.broker.second_step(checked[1]):
            # Plain password auth cannot ask for the code; the client falls back
            # to keyboard-interactive, which can.
            return False
        return self._accept(*checked)

    # ── Keyboard-interactive: password, then code when MFA is on ──

    def kbdint_auth_supported(self) -> bool:
        return True

    def get_kbdint_challenge(self, username: str, lang: str, submethods: str):
        self._stage, self._pending = "password", None
        return ("PAMX sign-in", "", "", [("PAMX password: ", False)])

    async def validate_kbdint_response(self, username: str, responses: list[str]):
        if len(responses) != 1:
            return self._reject()
        if self._stage == "password":
            checked = await self._check_password(username, responses[0])
            if checked is None:
                return self._reject()
            prompt = await self.broker.second_step(checked[1])
            if prompt is None:
                return self._accept(*checked)
            self._stage, self._pending, self._asked = "code", checked, None
            return ("PAMX sign-in", "", "", [(prompt, True)])
        if self._stage == "code" and self._pending is not None:
            login, actor = self._pending
            passed = await self.broker.answer_step(actor, responses[0].strip(), self._asked)
            if isinstance(passed, MoreDTO):
                self._asked = passed.state
                return ("PAMX sign-in", "", "", [(f"{passed.prompt}: ", True)])
            if passed is not None:
                return self._accept(login, passed)
        return self._reject()


class Gateway:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.node = settings.gateway_node or socket.gethostname()
        # The default company's; every other active company gets its own.
        self.broker = Broker(settings, self.node)
        self._brokers: dict[uuid.UUID, Broker] = {self.broker.tenant.tenant_id: self.broker}
        self.recording_dir = Path(settings.recording_dir).resolve()
        self.spool_dir = self.recording_dir / "spool"
        self.store = build_object_store(settings)
        self.bridges: set[Bridge | DesktopSession] = set()
        self.engines = EngineGate(self.broker.tenant)
        self.relay = Relay(settings) if settings.relay_host else None
        self.desktop = DesktopListener(self) if settings.guacd_host else None
        self.rdp = RdpListener(self.desktop) if self.desktop and settings.rdp_door else None
        self.server: asyncssh.SSHAcceptor | BalancedServer | None = None
        self._watcher: asyncio.Task | None = None
        self._heartbeat: asyncio.Task | None = None
        self.host_key_fingerprint = self.host_key = ""
        self._joining = asyncio.Lock()

    async def broker_for(self, login: GatewayLogin) -> tuple[Broker, str]:
        """The broker of the company in the login name, and the user name without it. An
        unknown company falls to the default one, where the whole name is an unknown user."""
        named = login.in_company()
        if named is not None:
            tenant = await registry.by_code(named[0])
            if tenant is not None:
                return await self.broker_of(tenant.context()), named[1]
        return self.broker, login.wardx_user

    async def broker_of(self, tenant: TenantContext) -> Broker:
        """The company's broker, first closing what this node left open in it."""
        async with self._joining:
            if tenant.tenant_id not in self._brokers:
                broker = Broker(self.settings, self.node, tenant)
                await self._join(broker)
                self._brokers[tenant.tenant_id] = broker
            return self._brokers[tenant.tenant_id]

    async def _join(self, broker: Broker) -> None:
        recovered = await broker.recover_orphans(self._salvage)
        if recovered:
            logger.warning(
                "gateway_orphan_sessions_closed", count=recovered, tenant=broker.tenant.slug
            )
        # Every node must present the same host key (HA_DR.md §5): refuse before listening.
        await broker.register_node(self.host_key_fingerprint, self.host_key)

    async def _join_new_tenants(self) -> None:
        for tenant in await registry.contexts():
            try:
                await self.broker_of(tenant)
            except Exception:
                logger.exception("gateway_tenant_failed", tenant=tenant.slug)

    async def start(self) -> None:
        self.recording_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.settings.desktop_files_dir:
            clear_leftovers(self.settings.desktop_files_dir)
        # Finished uploads that failed last time, then this node's orphaned sessions.
        uploaded = await upload_leftover_spools(self.store, self.spool_dir)
        if uploaded:
            logger.warning("gateway_leftover_recordings_uploaded", count=uploaded)
        host_key = load_host_key(resolve_gateway_host_key_file(self.settings))
        self.host_key_fingerprint = host_key.get_fingerprint("sha256")
        self.host_key = openssh_public(host_key)
        await self._join(self.broker)
        await self._join_new_tenants()
        await self._listen(
            server_host_keys=[host_key],
            process_factory=self._handle,
            encoding=None,
            line_editor=False,
            agent_forwarding=False,
            x11_forwarding=False,
            allow_scp=False,
            keepalive_interval=30,
            # Long enough to find the phone and answer what a company's system asks there.
            login_timeout=180,
        )
        if self.desktop:
            await self.desktop.start()
        if self.rdp:
            await self.rdp.start()
        if self.relay:
            await self.relay.start()
        self._watcher = asyncio.create_task(self._watch())
        self._heartbeat = asyncio.create_task(self._beat())
        logger.info(
            "gateway_listening",
            node=self.node,
            port=self.port,
            fingerprint=host_key.get_fingerprint("sha256"),
        )

    async def _listen(self, **options) -> None:
        options |= ssh_algorithms()
        where = self.settings.gateway_listen_host, self.settings.gateway_port
        if not self.settings.load_balancers:
            self.server = await asyncssh.create_server(lambda: _Listener(self), *where, **options)
            return

        async def serve(sock: socket.socket, address: str) -> None:
            try:
                await asyncssh.run_server(
                    sock, server_factory=lambda: _Listener(self, address), **options
                )
            except (OSError, asyncssh.Error):
                sock.close()  # left, or did not sign in

        self.server = BalancedServer(self.settings.load_balancers, serve)
        await self.server.start(*where)

    @property
    def port(self) -> int:
        return self.server.get_port() if self.server else 0

    async def stop(self) -> None:
        for task in (self._watcher, self._heartbeat):
            if task:
                task.cancel()
        if self.rdp:
            await self.rdp.stop()
        if self.desktop:
            await self.desktop.stop()
        if self.relay:
            self.relay.stop()
        await self.engines.stop()
        if self.server:
            self.server.close()
            # It waits for people to leave by themselves; whoever stops the gateway does not.
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(_STOP_SECONDS):
                    await self.server.wait_closed()
            for broker in self._brokers.values():
                with contextlib.suppress(Exception):
                    await broker.node_stopped()

    async def open_recording(self, grant, broker: Broker) -> RecordingWriter:
        version, key = await broker.files_key()
        return RecordingWriter(
            grant.session_id,
            files_key_version=version,
            files_key=key,
            store=self.store,
            spool_dir=self.spool_dir,
            flush_seconds=self.settings.recording_flush_seconds,
        )

    async def _salvage(self, lost) -> dict:
        return await salvage(self.store, lost.id)

    async def _beat(self) -> None:
        """Heartbeat: a node silent for WARDX_GATEWAY_LOST_SECONDS is treated as lost."""
        while True:
            await asyncio.sleep(self.settings.gateway_heartbeat_seconds)
            for broker in list(self._brokers.values()):
                try:
                    await broker.heartbeat()
                except Exception:
                    logger.warning(
                        "gateway_heartbeat_failed", node=self.node, tenant=broker.tenant.slug
                    )
            with contextlib.suppress(Exception):
                await self.engines.beat()
            with contextlib.suppress(Exception):
                await self._join_new_tenants()

    async def _handle(self, process: asyncssh.SSHServerProcess) -> None:
        conn = process.channel.get_connection()
        if conn.get_extra_info("wardx_login") is None:  # an engine
            process.exit(1)
            return
        login: GatewayLogin = conn.get_extra_info("wardx_login")
        actor: Actor = conn.get_extra_info("wardx_actor")
        broker: Broker = conn.get_extra_info("wardx_broker")
        mode = "exec" if process.command is not None else "shell"
        if process.subsystem is not None:
            process.stderr.write(alert("Subsystems (SFTP) are not available through the gateway."))
            process.exit(1)
            return
        try:
            grant = await broker.open(
                actor,
                target_name=login.target,
                account_username=login.account,
                mode=mode,
                command=process.command,
            )
        except GatewayDenied as exc:
            process.stderr.write(alert(str(exc)))
            process.exit(1)
            return
        bridge = Bridge(
            grant,
            process,
            broker,
            open_recording=functools.partial(self.open_recording, broker=broker),
            connect_timeout=self.settings.target_connect_timeout_seconds,
        )
        self.bridges.add(bridge)
        try:
            await bridge.run()
        finally:
            self.bridges.discard(bridge)

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(self.settings.gateway_watch_seconds)
            for broker in {b.broker for b in self.bridges}:
                with contextlib.suppress(Exception):
                    await self._close_due(broker)

    async def _close_due(self, broker: Broker) -> None:
        live = {b.grant.session_id: b for b in self.bridges if b.broker is broker}
        if await registry.by_id(broker.tenant.tenant_id) is None:
            for bridge in live.values():
                bridge.order_close(CloseOrder("terminated", "Your company was suspended in PAMX"))
            return
        orders = await broker.close_orders([b.grant for b in live.values()])
        for sid, order in orders.items():
            live[sid].order_close(order)
        if live:
            attended = await broker.attend(list(live))
            for sid, session in live.items():
                session.set_watched(sid in attended.watched)
            for sid, text in attended.messages:
                live[sid].tell(text)


async def run_gateway(settings: Settings) -> None:
    from src.core.app_factory import startup

    await startup(settings)
    gateway = Gateway(settings)
    await gateway.start()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    await stop.wait()
    await gateway.stop()
