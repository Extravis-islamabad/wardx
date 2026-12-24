"""The engines of sites at the SSH listener: signing in with a key, and asking for ``-R``.

An engine gets no shell, no session and no forwarding of its own. Its one request, to listen on a
port, opens no port either: it only tells PAMX where to send connections into the site.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from dataclasses import dataclass, field

import asyncssh
import structlog

from src.core.tenant import TenantContext, tenant_scope
from src.dependencies.sites import build_site_service
from src.services.platform.tenant_registry import registry
from src.transport.sites import Engine, Site, hub

logger = structlog.get_logger(__name__)

_LOGIN = re.compile(r"^(?:(?P<company>[^/%]+)/)?engine\.(?P<id>[0-9a-f-]{36})$")


def is_engine(username: str) -> bool:
    return bool(_LOGIN.match(username))


class _NoPort(asyncssh.SSHListener):
    """What the engine is told it opened."""

    def get_port(self) -> int:
        return 0

    def close(self) -> None:
        """Nothing to close."""

    async def wait_closed(self) -> None:
        """Nothing to wait for."""


@dataclass
class Admitted:
    """An engine whose key is right."""

    engine_id: uuid.UUID
    site: Site
    tenant: TenantContext
    conn: asyncssh.SSHServerConnection
    tunnels: list[Engine] = field(default_factory=list)


class EngineGate:
    def __init__(self, default: TenantContext) -> None:
        self._default = default
        self._connected: list[Admitted] = []
        self._tasks: set[asyncio.Task] = set()

    async def admit(
        self, username: str, key: asyncssh.SSHKey, conn: asyncssh.SSHServerConnection
    ) -> Admitted | None:
        named = _LOGIN.match(username)
        try:
            engine_id = uuid.UUID(named["id"])
        except ValueError:
            return None
        tenant = self._default
        if named["company"]:
            company = await registry.by_code(named["company"])
            if company is None:
                return None
            tenant = company.context()
        with tenant_scope(tenant):
            async with tenant.session_factory()() as session:
                site_id = await build_site_service(session).admit(
                    engine_id, key.get_fingerprint("sha256")
                )
        if site_id is None:
            return None
        return Admitted(engine_id, (tenant.tenant_id, site_id), tenant, conn)

    async def listen(self, engine: Admitted, host: str, port: int) -> asyncssh.SSHListener | bool:
        if engine.tunnels:
            return False
        tunnel = Engine(engine.conn, host, port)
        engine.tunnels.append(tunnel)
        self._connected.append(engine)
        hub.attach(engine.site, tunnel)
        peer = engine.conn.get_extra_info("peername")
        await self._tell(engine, "connected", peer[0] if peer else "")
        logger.info("site_engine_connected", engine=str(engine.engine_id))
        return _NoPort()

    def left(self, engine: Admitted) -> None:
        if not engine.tunnels:
            return
        hub.detach(engine.site, engine.tunnels.pop())
        self._connected.remove(engine)
        logger.info("site_engine_disconnected", engine=str(engine.engine_id))
        # The same engine may have dialled in again already.
        if all(e.engine_id != engine.engine_id for e in self._connected):
            task = asyncio.create_task(self._tell(engine, "disconnected"))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def _tell(self, engine: Admitted, what: str, *more: str) -> None:
        try:
            with tenant_scope(engine.tenant):
                async with engine.tenant.session_factory()() as session:
                    service = build_site_service(session)
                    await getattr(service, what)(engine.engine_id, engine.site[1], *more)
        except Exception:
            logger.exception("site_engine_not_recorded", engine=str(engine.engine_id))

    async def beat(self) -> None:
        """Show who is connected, and turn away who no longer may be."""
        for tenant in {e.tenant for e in self._connected}:
            here = [e for e in self._connected if e.tenant == tenant]
            allowed: set[uuid.UUID] = set()
            if await registry.by_id(tenant.tenant_id) is not None:
                with tenant_scope(tenant):
                    async with tenant.session_factory()() as session:
                        allowed = await build_site_service(session).seen(
                            {e.engine_id for e in here}
                        )
            for engine in here:
                if engine.engine_id not in allowed:
                    engine.conn.disconnect(asyncssh.DISC_BY_APPLICATION, "No longer allowed")

    async def stop(self) -> None:
        for engine in list(self._connected):
            self.left(engine)
            engine.conn.abort()
        await asyncio.gather(*self._tasks, return_exceptions=True)
