"""Reaching targets on networks PAMX is not on (docs/phase1/SITES.md).

A site's engine is an OpenSSH client that dialled in to the gateway and asked for ``-R <port>``:
through it PAMX opens connections inside the site, as SOCKS requests that ssh answers itself.
The gateway holds those connections (``hub``); every other process asks the gateway for one
(src/gateway/relay.py).

Everything that talks to a target does so to ``address`` and ``port``, so ``reached`` stands in
for the target with doors on this machine: small listeners, each leading to one port of it. What
is pinned (host keys, certificates) is checked at this end, so an engine can read and change
nothing that is encrypted.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import secrets
import socket
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import replace
from typing import Any

import asyncssh

from src.core.config import Settings, get_settings, resolve_jwt_secret
from src.core.enums import DEFAULT_PORTS, Platform, Protocol
from src.core.tenant import current_tenant
from src.transport.routeros_api import API_SSL_DEFAULT_PORT

OFFLINE = "no engine of its site is connected"
_CONNECT_SECONDS = 10
_TICKET_SECONDS = 30
_LOOK_SECONDS = 5
_CHUNK = 65536

# (company, site)
Site = tuple[uuid.UUID, uuid.UUID]
# asyncssh's channel streams read and write like asyncio's.
Streams = tuple[Any, Any]


class SiteOffline(OSError):
    """Nothing leads into the site now; the message is user-facing."""


class Engine:
    """One engine's connection, and the port it asked the gateway to listen on."""

    def __init__(self, conn: asyncssh.SSHServerConnection, host: str, port: int) -> None:
        self.conn = conn
        self._asked = (host, port)

    async def open(self, host: str, port: int) -> Streams:
        """A connection to an address in the site. ssh says yes before it has connected: a
        closed port shows as a connection that ends at once."""
        reader, writer = await self.conn.open_connection(*self._asked, "pamx", 0)
        try:
            writer.write(b"\x05\x01\x00")
            if await reader.readexactly(2) != b"\x05\x00":
                raise SiteOffline("the engine does not forward connections")
            name = host.encode("idna" if not host.isascii() else "ascii")
            writer.write(b"\x05\x01\x00\x03" + bytes([len(name)]) + name + port.to_bytes(2, "big"))
            if (await reader.readexactly(10))[1] != 0:
                raise ConnectionRefusedError(f"the engine could not reach {host}")
        except EOFError as exc:
            writer.close()
            raise ConnectionRefusedError(f"the engine could not reach {host}:{port}") from exc
        except BaseException:
            writer.close()
            raise
        return reader, writer


class Hub:
    """The engines connected to this gateway."""

    def __init__(self) -> None:
        self._engines: dict[Site, list[Engine]] = {}

    def attach(self, site: Site, engine: Engine) -> None:
        self._engines.setdefault(site, []).append(engine)

    def detach(self, site: Site, engine: Engine) -> None:
        left = [e for e in self._engines.get(site, []) if e is not engine]
        if left:
            self._engines[site] = left
        else:
            self._engines.pop(site, None)

    def has(self, site: Site) -> bool:
        return site in self._engines

    async def open(self, site: Site, host: str, port: int) -> Streams:
        """Through the engine that came last; an older one may be a dead connection."""
        for engine in reversed(self._engines.get(site, [])):
            try:
                async with asyncio.timeout(_CONNECT_SECONDS):
                    return await engine.open(host, port)
            except (asyncssh.Error, TimeoutError):
                continue
        raise SiteOffline(OFFLINE)


hub = Hub()


# ── Asking the gateway ──


def _sign(settings: Settings, body: bytes) -> str:
    key = hmac.digest(resolve_jwt_secret(settings).encode(), b"pamx site relay", hashlib.sha256)
    return hmac.new(key, body, hashlib.sha256).hexdigest()


def ticket(settings: Settings, site: Site, host: str, port: int) -> bytes:
    asked = {
        "company": str(site[0]),
        "site": str(site[1]),
        "host": host,
        "port": port,
        "until": time.time() + _TICKET_SECONDS,
        "once": secrets.token_hex(16),
    }
    body = json.dumps(asked).encode()
    return _sign(settings, body).encode() + b" " + body + b"\n"


def read_ticket(settings: Settings, line: bytes) -> dict:
    """What a ticket asks for, or ValueError."""
    mac, _, body = line.strip().partition(b" ")
    if not hmac.compare_digest(mac, _sign(settings, body).encode()):
        raise ValueError("not signed by this PAMX")
    asked = json.loads(body)
    if asked["until"] < time.time():
        raise ValueError("too old")
    return asked


Node = tuple[str, int]


def _gateways(settings: Settings) -> list[Node]:
    nodes = []
    for one in filter(None, (n.strip() for n in settings.relay_host.split(","))):
        name, _, port = one.partition(":")
        nodes.append((name, int(port or settings.relay_port)))
    return nodes


async def _ask(settings: Settings, node: Node, site: Site, host: str, port: int) -> Streams:
    writer = None
    try:
        async with asyncio.timeout(_CONNECT_SECONDS + 5):
            reader, writer = await asyncio.open_connection(*node)
            writer.write(ticket(settings, site, host, port))
            answer = (await reader.readline()).decode("utf-8", "replace").strip()
    except (OSError, TimeoutError) as exc:
        if writer is not None:
            writer.close()
        raise SiteOffline("the gateway, which its site is reached through, is down") from exc
    except BaseException:
        if writer is not None:
            writer.close()
        raise
    if answer != "ok":
        writer.close()
        raise SiteOffline(answer or OFFLINE)
    return reader, writer


async def _knows(settings: Settings, node: Node, site: Site) -> Node:
    """The node, if an engine of the site is connected to it; SiteOffline otherwise."""
    async with asyncio.timeout(_LOOK_SECONDS):
        _, writer = await _ask(settings, node, site, "", 0)
    writer.close()
    return node


async def _ask_gateway(settings: Settings, site: Site, host: str, port: int) -> Streams:
    """Through whichever gateway an engine of the site is connected to. All are asked at once,
    so one that is down costs no time while another leads there."""
    nodes = _gateways(settings)
    if len(nodes) == 1:
        return await _ask(settings, nodes[0], site, host, port)
    why: list[OSError] = []
    looking = [asyncio.create_task(_knows(settings, node, site)) for node in nodes]
    try:
        for found in asyncio.as_completed(looking):
            try:
                return await _ask(settings, await found, site, host, port)
            except OSError as exc:  # also TimeoutError
                why.append(exc)
    finally:
        for task in looking:
            task.cancel()
        await asyncio.gather(*looking, return_exceptions=True)
    # What a gateway that answered said tells more than that another one is down.
    told = [e for e in why if isinstance(e, SiteOffline) and e.__cause__ is None]
    raise next((e for e in told if str(e) != OFFLINE), None) or SiteOffline(
        OFFLINE if told else "no gateway, which its site is reached through, answers"
    )


async def dial(site_id: uuid.UUID, host: str, port: int, company: uuid.UUID | None = None):
    """A connection to an address in the site; SiteOffline when nothing leads there."""
    site = (company or current_tenant().tenant_id, site_id)
    settings = get_settings()
    if hub.has(site) or not settings.relay_host:
        return await hub.open(site, host, port)
    return await _ask_gateway(settings, site, host, port)


async def check(site_id: uuid.UUID, company: uuid.UUID | None = None) -> None:
    """SiteOffline unless an engine is connected."""
    site = (company or current_tenant().tenant_id, site_id)
    settings = get_settings()
    if hub.has(site):
        return
    if not settings.relay_host:
        raise SiteOffline(OFFLINE)
    _, writer = await _ask_gateway(settings, site, "", 0)
    writer.close()


# ── Doors ──


async def _pump(reader, writer) -> None:
    while data := await reader.read(_CHUNK):
        writer.write(data)
        await writer.drain()
    if writer.can_write_eof():
        writer.write_eof()


async def join(near: Streams, far: Streams) -> None:
    """Carry both ways until both ends are done, or either breaks."""
    pumps = [
        asyncio.create_task(_pump(near[0], far[1])),
        asyncio.create_task(_pump(far[0], near[1])),
    ]
    try:
        await asyncio.wait(pumps, return_when=asyncio.FIRST_EXCEPTION)
    finally:
        for pump in pumps:
            pump.cancel()
        await asyncio.gather(*pumps, return_exceptions=True)
        near[1].close()
        far[1].close()


async def _door(
    open_far: Callable[[], Awaitable[Streams]], here: str, visitors: frozenset[str]
) -> asyncio.Server:
    async def accept(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if visitors and writer.get_extra_info("peername")[0] not in visitors:
            writer.close()
            return
        try:
            far = await open_far()
        except OSError:
            writer.close()
            return
        await join((reader, writer), far)

    return await asyncio.start_server(accept, here, 0)


@contextlib.asynccontextmanager
async def doors(
    site_id: uuid.UUID,
    places: list[tuple[str, int]],
    *,
    towards: tuple[str, int] | None = None,
    company: uuid.UUID | None = None,
) -> AsyncIterator[tuple[str, list[int]]]:
    """(address here, a port for each place) while the context lasts; what was connected by then
    stays connected. ``towards``: another server that has to come in, such as guacd."""
    await check(site_id, company)
    company = company or current_tenant().tenant_id
    here, visitors = "127.0.0.1", frozenset[str]()
    if towards is not None:
        here, there = await asyncio.to_thread(_facing, *towards)
        visitors = frozenset({here, there})
    opened: list[asyncio.Server] = []
    try:
        for host, port in places:

            def far(host=host, port=port):
                return dial(site_id, host, port, company)

            opened.append(await _door(far, here, visitors))
        yield here, [s.sockets[0].getsockname()[1] for s in opened]
    finally:
        for server in opened:
            server.close()


def _facing(host: str, port: int) -> tuple[str, str]:
    """This machine's address as the other server sees it, and that server's."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect((host, port))  # sends nothing
        return probe.getsockname()[0], probe.getpeername()[0]


def _second_port(target) -> int:
    """Where a target's management API, or a remote desktop host's SSH, listens."""
    if target.api_port:
        return target.api_port
    if target.platform == Platform.MIKROTIK_ROUTEROS:
        return API_SSL_DEFAULT_PORT
    return DEFAULT_PORTS[Protocol.SSH]


@contextlib.asynccontextmanager
async def reached(
    target, *, towards: tuple[str, int] | None = None, company: uuid.UUID | None = None
):
    """The target as it can be connected to from here: itself, or doors that lead to it."""
    if target.site_id is None:
        yield target
        return
    places = [(target.address, target.port)]
    if hasattr(target, "api_port"):  # a session has no use for it
        places.append((target.address, _second_port(target)))
    async with doors(target.site_id, places, towards=towards, company=company) as (here, ports):
        yield replace(
            target, address=here, port=ports[0], **({"api_port": ports[1]} if ports[1:] else {})
        )
