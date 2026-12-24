"""The WebSocket browsers open a remote desktop or a web session on, served by the gateway process.

It listens on the private network; the web server forwards one path to it. A connection
needs a ticket from the API (src/services/sessions/desktop_ticket_service.py).
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
from typing import TYPE_CHECKING

import uvicorn
from starlette.applications import Starlette
from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocket

from src.core.client_ip import source_ip
from src.core.enums import Protocol
from src.gateway.broker import Broker, GatewayDenied
from src.gateway.desktop import DENIED, DesktopSession, say_goodbye
from src.gateway.rdp.screen import RdpScreen
from src.gateway.web import WebSession
from src.services.platform.tenant_registry import registry
from src.services.sessions.desktop_ticket_service import ticket_tenant

if TYPE_CHECKING:
    from src.gateway.server import Gateway

PATH = "/api/v1/sessions/desktop"
_SUBPROTOCOL = "guacamole"
Size = tuple[int, int, int]  # width, height, dots per inch
_STALE = "This link has expired. Open the session again from PAMX."


class _Server(uvicorn.Server):
    @contextlib.contextmanager
    def capture_signals(self):
        yield  # the gateway handles them


def _number(ws: WebSocket, name: str, default: int, low: int, high: int) -> int:
    value = ws.query_params.get(name, "")
    number = int(value) if value.isascii() and value.isdigit() and len(value) < 6 else default
    return min(max(number, low), high)


class DesktopListener:
    def __init__(self, gateway: Gateway) -> None:
        self._gateway = gateway
        self.settings = self._settings = gateway.settings
        self._live = 0
        self._task: asyncio.Task | None = None
        self._server = _Server(
            uvicorn.Config(
                Starlette(routes=[WebSocketRoute(PATH, self._handle)]),
                host=self._settings.gateway_listen_host,
                port=self._settings.desktop_port,
                log_config=None,
                access_log=False,  # the address holds the ticket
                proxy_headers=False,  # src/core/client_ip.py decides whom to believe
                lifespan="off",
                ws_max_size=65536,
                timeout_graceful_shutdown=5,
            )
        )

    @property
    def port(self) -> int:
        return self._server.servers[0].sockets[0].getsockname()[1]

    async def start(self) -> None:
        self._task = asyncio.create_task(self._server.serve())
        while not self._server.started:
            if self._task.done():
                self._task.result()
                raise RuntimeError("the remote desktop listener did not start")
            await asyncio.sleep(0.02)

    async def stop(self) -> None:
        self._server.should_exit = True
        if self._task:
            await self._task

    async def _broker(self, ticket: str) -> Broker | None:
        tenant_id = ticket_tenant(ticket)
        tenant = await registry.by_id(tenant_id) if tenant_id else None
        return await self._gateway.broker_of(tenant.context()) if tenant else None

    async def _handle(self, ws: WebSocket) -> None:
        await ws.accept(subprotocol=_SUBPROTOCOL)
        await self.serve(
            ws,
            ws.query_params.get("ticket", ""),
            source_ip(ws, self._settings.trusted_proxies),
            (
                _number(ws, "width", 1280, 640, 3840),
                _number(ws, "height", 800, 480, 2160),
                _number(ws, "dpi", 96, 72, 300),
            ),
        )

    async def serve(
        self, ws: WebSocket | RdpScreen, ticket: str, address: str | None, size: Size
    ) -> None:
        """One session on a screen, whichever way it came in."""
        if self._live >= self._settings.desktop_max_sessions:
            await say_goodbye(ws, "Too many remote desktops are open. Try again later.", DENIED)
            return
        self._live += 1
        try:
            await self._open(ws, ticket, address, size)
        finally:
            self._live -= 1

    async def _open(
        self, ws: WebSocket | RdpScreen, ticket: str, address: str | None, size: Size
    ) -> None:
        broker = await self._broker(ticket)
        taken = await broker.take_desktop_ticket(ticket, address) if broker else None
        if taken is None:
            await say_goodbye(ws, _STALE, DENIED)
            return
        try:
            grant = await broker.open_desktop(*taken)
        except GatewayDenied as exc:
            await say_goodbye(ws, str(exc), DENIED)
            return
        if isinstance(ws, RdpScreen):
            ws.transfers = grant.transfers
        kind = WebSession if grant.target.protocol == Protocol.HTTPS else DesktopSession
        session = kind(
            grant,
            ws,
            broker,
            open_recording=functools.partial(self._gateway.open_recording, broker=broker),
            settings=self._settings,
            size=size,
        )
        self._gateway.bridges.add(session)
        try:
            await session.run()
        finally:
            self._gateway.bridges.discard(session)
