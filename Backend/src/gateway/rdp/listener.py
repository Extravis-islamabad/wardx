"""The port people connect their own RDP client to (mstsc and others).

The console hands out an .rdp file whose user name is a ticket: it works once, for a short
time and from the same address (src/services/sessions/desktop_ticket_service.py). There is no
password to type here and none is looked at, so signing in, MFA and approvals stay in the
console, and there is nothing to guess.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import socket
import ssl
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

import structlog
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from src.core.config import Settings, resolve_gateway_host_key_file
from src.gateway.balancer import real_address
from src.gateway.rdp import share, wire
from src.gateway.rdp.clipboard import CHANNEL
from src.gateway.rdp.screen import RdpScreen
from src.gateway.rdp.stream import RdpStream

if TYPE_CHECKING:
    from src.gateway.desktop_listener import DesktopListener

logger = structlog.get_logger(__name__)

_OPENING_SECONDS = 20
_MAX_OPENING = 30  # connections that have not proved anything yet
_DPI = 96
_YEARS = 5


def certificate_file(settings: Settings) -> Path:
    """The given certificate, or one made on first use, kept beside the SSH host key."""
    if settings.rdp_cert_file:
        return Path(settings.rdp_cert_file)
    path = resolve_gateway_host_key_file(settings).with_name("rdp_tls.pem")
    if path.exists():
        return path
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, settings.gateway_public_host[:64])])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=365 * _YEARS))
        .sign(key, hashes.SHA256())
    )
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ) + certificate.public_bytes(serialization.Encoding.PEM)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
        file.write(pem)
    logger.info("rdp_certificate_generated", path=str(path))
    return path


class RdpListener:
    def __init__(self, desktops: DesktopListener) -> None:
        self._desktops = desktops
        self._settings = desktops.settings
        self._server: asyncio.Server | None = None
        self._tls: ssl.SSLContext | None = None
        self._opening = 0
        self._tasks: set[asyncio.Task] = set()

    @property
    def port(self) -> int:
        return self._server.sockets[0].getsockname()[1]

    async def start(self) -> None:
        self._tls = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        self._tls.load_cert_chain(certificate_file(self._settings))
        self._server = await asyncio.start_server(
            self._handle, self._settings.gateway_listen_host, self._settings.rdp_port
        )

    async def stop(self) -> None:
        self._server.close()
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        self._tasks.add(task)
        address = writer.get_extra_info("peername")[0]
        try:
            if self._opening >= _MAX_OPENING:
                return
            writer.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
            self._opening += 1
            try:
                async with asyncio.timeout(_OPENING_SECONDS):
                    address = await real_address(
                        address, self._settings.load_balancers, reader.readexactly
                    )
                    ticket, screen = await self._open(reader, writer)
            finally:
                self._opening -= 1
            try:
                await self._desktops.serve(screen, ticket, address, (*screen.size, _DPI))
            finally:
                await screen.finish()
        except (OSError, EOFError, TimeoutError, wire.WireError) as exc:
            if isinstance(exc, asyncio.IncompleteReadError) and not exc.partial:
                return  # said nothing: a load balancer looking whether the port answers
            logger.info("rdp_client_refused", source_ip=address, reason=str(exc)[:200])
        except Exception:
            logger.exception("rdp_client_failed", source_ip=address)
        finally:
            self._tasks.discard(task)
            with contextlib.suppress(Exception):
                writer.close()
                async with asyncio.timeout(1):
                    await writer.wait_closed()
            writer.transport.abort()

    async def _open(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> tuple[str, RdpScreen]:
        """Everything up to an empty screen: (the ticket, the screen)."""
        stream = RdpStream(reader, writer)
        asked = wire.asked_for(await stream.packet())
        await stream.send(wire.negotiated(tls=bool(asked & wire.TLS)))
        if not asked & wire.TLS:
            raise wire.WireError("a client without TLS")
        await writer.start_tls(self._tls)
        client = wire.read_connect(await stream.packet())
        await stream.send(wire.connected(client, asked))
        ticket = await self._join(stream)
        size = min(max(client.width, 640), 3840) & ~3, min(max(client.height, 480), 2160)
        await stream.send(wire.licensed() + share.demand_active(*size))
        large_pointers = await self._activate(stream)
        return ticket, RdpScreen(
            stream,
            size,
            clipboard_channel=client.channel(CHANNEL),
            large_pointers=large_pointers,
        )

    async def _join(self, stream: RdpStream) -> str:
        """Channels, then the sign-in that names the ticket."""
        while True:
            cursor = wire.mcs(await stream.packet())
            kind = cursor.u8() >> 2
            if kind == wire.ATTACH_USER:
                await stream.send(wire.user_attached())
            elif kind == wire.JOIN_CHANNEL:
                cursor.take(2)
                await stream.send(wire.channel_joined(cursor.be16()))
            elif kind == wire.SEND_DATA:
                cursor.take(5)
                return wire.read_user_name(wire.Cursor(cursor.take(cursor.per_length())))
            elif kind != wire.ERECT_DOMAIN:
                raise wire.WireError("unexpected message")

    async def _activate(self, stream: RdpStream) -> bool:
        large_pointers = False
        while True:
            fast, packet = await stream.receive()
            if fast:
                continue
            sent = wire.from_client(wire.mcs(packet))
            if sent is None:
                raise wire.WireError("the client left")
            channel, body = sent
            if channel != wire.IO_CHANNEL:
                continue
            kind, data, body = share.share_message(body)
            if kind == share.CONFIRM:
                large_pointers = share.large_pointers(body)
            elif answer := share.answer(data, body):
                await stream.send(answer)
                if data == share.FONTS:
                    return large_pointers
