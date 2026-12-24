"""The only way out for one session's browser: a proxy that knows which hosts it may reach.

Only HTTPS tunnels are made, so nothing travels in the clear, and never to this machine or to
a cloud's metadata address, whatever a name resolves to.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import socket

_CONNECT_SECONDS = 15
_HEAD_SECONDS = 10


def host_allowed(host: str, port: int, target: tuple[str, int], extra: list[str]) -> bool:
    host = host.lower().rstrip(".")
    if (host, port) == (target[0].lower(), target[1]):
        return True
    if port != 443:
        return False
    return any(
        host.endswith(name[1:]) if name.startswith("*.") else host == name
        for name in (n.lower() for n in extra)
    )


def address_allowed(address: str) -> bool:
    ip = ipaddress.ip_address(address.partition("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return not (ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified)


class SessionProxy:
    def __init__(
        self, target: tuple[str, int], extra: list[str], via: dict[str, list] | None = None
    ) -> None:
        self._target = target
        self._extra = extra
        # Hosts on a network only the gateway reaches: it opened a way to each.
        self._via = via or {}
        self._server: asyncio.Server | None = None
        self._tasks: set[asyncio.Task] = set()

    async def start(self) -> int:
        self._server = await asyncio.start_server(self._accept, "127.0.0.1", 0)
        return self._server.sockets[0].getsockname()[1]

    def stop(self) -> None:
        if self._server:
            self._server.close()
        for task in self._tasks:
            task.cancel()

    async def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        self._tasks.add(task)
        try:
            await self._tunnel(reader, writer)
        except (OSError, TimeoutError, ValueError, asyncio.IncompleteReadError):
            pass
        except asyncio.LimitOverrunError:
            pass
        finally:
            self._tasks.discard(task)
            writer.close()

    async def _tunnel(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        async with asyncio.timeout(_HEAD_SECONDS):
            head = await reader.readuntil(b"\r\n\r\n")
        method, where, *_ = head.split(b"\r\n", 1)[0].decode("latin-1").split(" ")
        host, _, port = where.rpartition(":")
        host = host.strip("[]")
        if method != "CONNECT" or not host_allowed(host, int(port), self._target, self._extra):
            writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
            await writer.drain()
            return
        found = await self._reach(host, int(port))
        if found is None:
            writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\n\r\n")
            await writer.drain()
            return
        far_reader, far_writer = found
        writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        try:
            await writer.drain()
            pumps = [
                asyncio.create_task(_pump(reader, far_writer)),
                asyncio.create_task(_pump(far_reader, writer)),
            ]
            try:
                await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for pump in pumps:
                    pump.cancel()
                await asyncio.gather(*pumps, return_exceptions=True)
        finally:
            far_writer.close()

    async def _reach(self, host: str, port: int):
        """Connects to an address that was checked, not to the name again."""
        try:
            async with asyncio.timeout(_CONNECT_SECONDS):
                if way := self._via.get(f"{host.lower().rstrip('.')}:{port}"):
                    return await asyncio.open_connection(way[0], int(way[1]))
                loop = asyncio.get_running_loop()
                for info in await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM):
                    address = info[4][0]
                    if address_allowed(address):
                        with contextlib.suppress(OSError):
                            return await asyncio.open_connection(address, port)
        except (OSError, TimeoutError):
            return None
        return None


async def _pump(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    with contextlib.suppress(OSError):
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
