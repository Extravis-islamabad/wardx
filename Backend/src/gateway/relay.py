"""Hands connections into sites to PAMX's other processes: the API and the scheduler.

They come over the private network with a signed ticket that says where to, usable once. Nothing
else is let in; never publish the port.
"""

from __future__ import annotations

import asyncio
import time
import uuid

import structlog

from src.core.config import Settings
from src.transport.sites import OFFLINE, SiteOffline, hub, join, read_ticket

logger = structlog.get_logger(__name__)

_TICKET_WAIT_SECONDS = 5


class Relay:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._server: asyncio.Server | None = None
        self._used: dict[str, float] = {}

    async def start(self) -> None:
        self._server = await asyncio.start_server(
            self._accept,
            self._settings.gateway_listen_host,
            self._settings.relay_port,
        )

    @property
    def port(self) -> int:
        return self._server.sockets[0].getsockname()[1]

    def stop(self) -> None:
        if self._server:
            self._server.close()

    def _first_use(self, asked: dict) -> bool:
        now = time.time()
        self._used = {once: until for once, until in self._used.items() if until > now}
        if asked["once"] in self._used:
            return False
        self._used[asked["once"]] = asked["until"]
        return True

    async def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            async with asyncio.timeout(_TICKET_WAIT_SECONDS):
                asked = read_ticket(self._settings, await reader.readline())
            if not self._first_use(asked):
                raise ValueError("used before")
            site = (uuid.UUID(asked["company"]), uuid.UUID(asked["site"]))
        except (ValueError, KeyError, OSError, TimeoutError) as exc:
            logger.warning("site_relay_refused", reason=str(exc) or "no ticket")
            writer.close()
            return
        try:
            if not asked["host"]:  # only wants to know
                writer.write(b"ok\n" if hub.has(site) else f"{OFFLINE}\n".encode())
                await writer.drain()
                writer.close()
                return
            far = await hub.open(site, asked["host"], asked["port"])
        except (SiteOffline, ConnectionError) as exc:
            writer.write(f"{exc}\n".encode())
            writer.close()
            return
        writer.write(b"ok\n")
        await join((reader, writer), far)
