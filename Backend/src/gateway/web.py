"""One web session: a site in a browser on the server, signed in with the vaulted password.

The browser service signs in first; only then is its screen joined, through guacd like a remote
desktop. From there on everything is as in desktop.py: recording, kill switch, limits.
"""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import replace

import structlog

from src.gateway.broker import CloseOrder
from src.gateway.desktop import INTERNAL, DesktopSession, SessionFailed
from src.gateway.guac import GuacdConnection, encode
from src.transport.db_tls import fetch_certificate
from src.transport.routeros_api import Unavailable
from src.transport.sites import doors
from src.transport.web_browser import (
    BrowserConnection,
    WebRequest,
    key_pin,
    trusted_by_authorities,
)

logger = structlog.get_logger(__name__)

# Two forms (user name, then password) and the answer after them, with the page loads between.
_SIGN_IN_SECONDS = 90
# The browser's tunnel gives up after 15 silent seconds.
_ALIVE_SECONDS = 5


class WebSession(DesktopSession):
    _browser: BrowserConnection | None = None
    _watch: asyncio.Task | None = None

    async def _open_screen(self) -> GuacdConnection:
        target, settings = self.grant.target, self._settings
        login = target.web_login
        via = await self._way_in(target, login.get("hosts") or [])
        pin = await self._trusted_key()
        host = f"[{target.address}]" if ":" in target.address else target.address
        port = "" if target.port == 443 else f":{target.port}"
        request = WebRequest(
            url=f"https://{host}{port}{login.get('path') or '/'}",
            username=self.grant.account_username,
            password=self.grant.secret,
            size=self._size[:2],
            hosts=login.get("hosts") or [],
            selectors={
                name: login[key]
                for name, key in (
                    ("username", "username_field"),
                    ("password", "password_field"),
                    ("submit", "submit_button"),
                )
                if login.get(key)
            },
            spki=pin,
            via=via,
        )
        try:
            self._browser = await self._while_waiting(
                BrowserConnection.open(
                    settings.browser_host, settings.browser_port, request, _SIGN_IN_SECONDS
                )
            )
        except Unavailable as exc:
            raise SessionFailed(f"Could not open {target.name}: {exc}") from exc
        if not self._browser.signed_in:
            logger.warning("web_sign_in_unsure", target=target.name)
        await self.broker.web_sign_in(self.grant, worked=self._browser.signed_in)
        self._watch = asyncio.create_task(self._until_closed())
        return await GuacdConnection.open(
            settings.guacd_host,
            settings.guacd_port,
            protocol="vnc",
            params={
                "hostname": settings.browser_host,
                "port": str(self._browser.port),
                "password": self._browser.password,
                "disable-copy": "true",
                "disable-paste": "true",
            },
            size=self._size,
            wait_seconds=settings.target_connect_timeout_seconds,
        )

    async def _way_in(self, target, hosts: list[str]) -> dict[str, list]:
        """For a target in a site: where the browser finds each host instead."""
        if target.site_id is None:
            return {}
        places = [(target.address, target.port)]
        places += [(h.lower(), 443) for h in hosts if not h.startswith("*.")]
        here, ports = await self._enter(
            doors(
                target.site_id,
                places,
                towards=(self._settings.browser_host, self._settings.browser_port),
                company=self.broker.tenant.tenant_id,
            )
        )
        self._near = replace(target, address=here, port=ports[0])
        return {
            f"{host.lower()}:{port}": [here, door]
            for (host, port), door in zip(places, ports, strict=True)
        }

    async def _trusted_key(self) -> str | None:
        """None for a site whose certificate is good by itself; otherwise the key of the
        pinned one, which has to be the one it shows now."""
        target, wait = self.grant.target, self._settings.target_connect_timeout_seconds
        near = self._near
        try:
            if await trusted_by_authorities(near.address, near.port, wait, target.address):
                return None
            pem, fingerprint = await fetch_certificate(None, near.address, near.port, wait)
        except Unavailable as exc:
            raise SessionFailed(f"Could not reach {target.name}: {exc}") from exc
        await self._require_pin(pem, fingerprint)
        return key_pin(pem)

    async def _while_waiting(self, work):
        """The sign-in, unless the session is ended first; the browser hears from us meanwhile."""
        task = asyncio.create_task(work)
        ordered = asyncio.create_task(self._ordered.wait())
        try:
            while True:
                done, _ = await asyncio.wait(
                    {task, ordered}, timeout=_ALIVE_SECONDS, return_when=asyncio.FIRST_COMPLETED
                )
                if task in done:
                    return task.result()
                if ordered in done:
                    raise SessionFailed(self._order.reason)
                await self._send(encode(INTERNAL, "ping", 0))
        finally:
            ordered.cancel()
            if not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Unavailable):
                    await task

    async def _until_closed(self) -> None:
        await self._browser.ended()
        self.order_close(CloseOrder("closed", "The browser was closed"))

    async def _close(self, status: str, reason: str, code: int) -> None:
        if self._watch is not None:
            self._watch.cancel()
        if self._browser is not None:
            self._browser.close()
        await super()._close(status, reason, code)
