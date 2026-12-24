"""Who is really there, when a load balancer hands a connection on.

A load balancer opens its own connection to the gateway, so everyone would seem to come from it:
sign-in networks, tickets and the audit trail need the real address. It says so in a PROXY header
(version 1 or 2, as HAProxy, F5, NGINX and the clouds send) before anything else. Only the
addresses in ``WARDX_LOAD_BALANCERS`` are believed, and those must send one; from anyone else the
same bytes are not a header but a broken client.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Sequence

import structlog

from src.core.client_ip import in_networks, parse_networks

logger = structlog.get_logger(__name__)

_V2 = b"\r\n\r\n\x00\r\nQUIT\n"
_HEADER_SECONDS = 5
_MAX_WAITING = 200
_V1_MAX = 107
_V2_MAX = 4096

Read = Callable[[int], Awaitable[bytes]]


class BadHeader(ConnectionError):
    """A load balancer that does not say who is there."""


def _v1(line: bytes) -> str | None:
    words = line.decode("ascii", "replace").split()
    if len(words) >= 2 and words[1] == "UNKNOWN":
        return None
    if len(words) != 6 or words[1] not in ("TCP4", "TCP6"):
        raise BadHeader("not a PROXY header")
    return str(ipaddress.ip_address(words[2]))


def _v2(kind: int, family: int, body: bytes) -> str | None:
    if kind >> 4 != 2:
        raise BadHeader("an unknown version of the PROXY header")
    size = {1: 4, 2: 16}.get(family >> 4)
    if kind & 0xF == 0 or size is None:  # the balancer's own connection, such as a check
        return None
    if len(body) < size:
        raise BadHeader("a PROXY header that is too short")
    return str(ipaddress.ip_address(body[:size]))


async def _header(read: Read) -> str | None:
    """The address in the header, and not a byte read beyond it."""
    start = await read(len(_V2))
    if start == _V2:
        kind, family, high, low = await read(4)
        length = high << 8 | low
        if length > _V2_MAX:
            raise BadHeader("a PROXY header that is too long")
        return _v2(kind, family, await read(length) if length else b"")
    if not start.startswith(b"PROXY "):
        raise BadHeader("no PROXY header")
    while not start.endswith(b"\r\n"):
        if len(start) >= _V1_MAX:
            raise BadHeader("a PROXY header that is too long")
        start += await read(1)
    return _v1(start)


async def real_address(peer: str, balancers: Sequence[str], read: Read) -> str:
    """The address of whoever is behind ``peer``; itself, unless it is a load balancer."""
    if not balancers or not in_networks(peer, parse_networks(balancers)):
        return peer
    try:
        async with asyncio.timeout(_HEADER_SECONDS):
            return await _header(read) or peer
    except ValueError as exc:
        raise BadHeader("a PROXY header without a real address") from exc


class BalancedServer:
    """Accepts connections itself, to read the header before whoever serves them."""

    def __init__(
        self,
        balancers: Sequence[str],
        serve: Callable[[socket.socket, str], Awaitable[None]],
    ) -> None:
        self._balancers = balancers
        self._serve = serve
        self._sock: socket.socket | None = None
        self._loop_task: asyncio.Task | None = None
        self._tasks: set[asyncio.Task] = set()

    async def start(self, host: str, port: int) -> None:
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        self._sock = socket.create_server((host, port), family=family, backlog=128)
        self._sock.setblocking(False)
        self._loop_task = asyncio.create_task(self._accept())

    def get_port(self) -> int:
        return self._sock.getsockname()[1]

    async def _accept(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            try:
                sock, peer = await loop.sock_accept(self._sock)
            except OSError:
                await asyncio.sleep(0.1)  # out of files, or a client that has left already
                continue
            if len(self._tasks) >= _MAX_WAITING:
                sock.close()
                continue
            task = asyncio.create_task(self._one(sock, peer[0]))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _one(self, sock: socket.socket, peer: str) -> None:
        loop = asyncio.get_running_loop()

        async def read(count: int) -> bytes:
            data = b""
            while len(data) < count:
                more = await loop.sock_recv(sock, count - len(data))
                if not more:
                    raise EOFError
                data += more
            return data

        try:
            sock.setblocking(False)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            address = await real_address(peer, self._balancers, read)
        except EOFError:  # a balancer looking whether the port answers
            sock.close()
        except (OSError, TimeoutError) as exc:
            logger.warning("load_balancer_refused", peer=peer, reason=str(exc) or "no header")
            sock.close()
        except BaseException:
            sock.close()
            raise
        else:
            await self._serve(sock, address)

    def close(self) -> None:
        for task in (self._loop_task, *self._tasks):
            if task:
                task.cancel()
        if self._sock:
            self._sock.close()

    async def wait_closed(self) -> None:
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.gather(self._loop_task, *self._tasks, return_exceptions=True)
