"""One remote desktop session: browser <-> gateway <-> guacd <-> target.

The gateway logs in with the vaulted password; the browser only ever receives the picture.
What the browser sends is limited to keyboard, mouse and window size. Everything drawn is
recorded as it is forwarded, with the pointer but not the keys (they would include any
password typed on the remote screen).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
from collections.abc import Awaitable, Callable

import structlog
from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState

from src.core.config import Settings
from src.gateway.broker import Broker, CloseOrder, Grant
from src.gateway.guac import GuacdConnection, GuacError, InstructionParser, encode
from src.gateway.recording_writer import RecordingWriter
from src.transport import rdp_tls
from src.transport.routeros_api import Unavailable

logger = structlog.get_logger(__name__)

# Nothing else from the browser reaches guacd: no clipboard, files or connection changes.
ALLOWED = frozenset({"sync", "key", "mouse", "touch", "size", "ack", "nop", "disconnect"})
INTERNAL = ""  # the tunnel's own messages: its id and pings
# Guacamole status codes: what the browser shows, and what the session is recorded as.
SERVER_ERROR, SESSION_CLOSED, DENIED = 0x0200, 0x020B, 0x0303
_ENDED = {0x0000, 0x0209, 0x020A, SESSION_CLOSED}
_SEND_SECONDS = 5
_PROBE_SECONDS = 8


def split_domain(username: str) -> tuple[str, str]:
    r"""(domain, user) of ``DOMAIN\user``; ``user@domain`` is understood as it is."""
    domain, separator, user = username.partition("\\")
    return (domain, user) if separator else ("", username)


class _Failed(Exception):
    """Ends the session; the message is shown to the user."""


class _Recording:
    def __init__(self, writer: RecordingWriter) -> None:
        self._writer = writer
        self._hash = hashlib.sha256()
        self.size = 0

    def add(self, text: str) -> None:
        data = text.encode()
        self._writer.write(data)
        self._hash.update(data)
        self.size += len(data)

    async def close(self) -> dict:
        stored = await self._writer.close()
        return {
            "recording_sha256": self._hash.hexdigest(),
            "recording_bytes": self.size,
            "recording": {
                "recording_key": stored.key,
                "recording_encrypted": True,
                "recording_incomplete": False,
                "recording_ciphertext_sha256": stored.ciphertext_sha256,
            },
        }


class DesktopSession:
    def __init__(
        self,
        grant: Grant,
        ws: WebSocket,
        broker: Broker,
        *,
        open_recording: Callable[[Grant], Awaitable[RecordingWriter]],
        settings: Settings,
        size: tuple[int, int, int],
    ) -> None:
        self.grant = grant
        self.broker = broker
        self._ws = ws
        self._open_recording = open_recording
        self._settings = settings
        self._size = size
        self._recording: _Recording | None = None
        self._guacd: GuacdConnection | None = None
        self._order: CloseOrder | None = None
        self._ordered = asyncio.Event()
        # guacd's last error instruction: why the remote side ended it.
        self._error: tuple[str, int] | None = None
        self._from_target = 0
        self._from_user = 0

    def order_close(self, order: CloseOrder) -> None:
        """Kill switch: called by the gateway's watcher."""
        if self._order is None:
            self._order = order
            self._ordered.set()

    async def run(self) -> None:
        status, reason, code = "closed", "Session ended", SESSION_CLOSED
        try:
            # No recording, no session: a failure here ends it before any target contact.
            self._recording = _Recording(await self._open_recording(self.grant))
            # First, so the browser's own 15-second timer starts over.
            await self._send(encode(INTERNAL, str(self.grant.session_id)))
            security, pin = await self._check_certificate()
            self._guacd = await self._connect(security, pin)
            await self._run_pumps()
            if self._order is not None:
                status, reason = self._order.status, self._order.reason
            elif self._error is not None:
                reason, code = self._error
                status = "closed" if code in _ENDED else "failed"
        except (_Failed, GuacError) as exc:
            status, reason, code = "failed", str(exc), SERVER_ERROR
        except Exception:
            logger.exception("desktop_session_error", session_id=str(self.grant.session_id))
            status, reason, code = "failed", "Gateway error", SERVER_ERROR
        finally:
            await self._close(status, reason, code)

    # ── Opening ──

    async def _check_certificate(self) -> tuple[str, str]:
        """(security to sign in with, the certificate guacd must meet). The first
        certificate a host shows is pinned; another one later ends the session."""
        target = self.grant.target
        try:
            found = await rdp_tls.probe(
                target.address,
                target.port,
                min(_PROBE_SECONDS, self._settings.target_connect_timeout_seconds),
            )
        except Unavailable as exc:
            raise _Failed(f"Could not reach {target.name}: {exc}") from exc
        if target.tls_cert_fingerprint is None and not target.tls_cert_mismatch:
            if not await self.broker.pin_certificate(self.grant, found.pem, found.fingerprint):
                raise _Failed(f"The certificate of {target.name} was just pinned. Connect again.")
        elif found.fingerprint != target.tls_cert_fingerprint:
            await self.broker.certificate_mismatch(self.grant, found.fingerprint)
            raise _Failed(
                f"{target.name} shows another certificate than the one pinned. Nothing was "
                "sent to it. An administrator can compare and accept it under Targets."
            )
        elif target.tls_cert_mismatch:
            raise _Failed(
                f"{target.name} recently showed another certificate. An administrator has to "
                "compare and accept it under Targets first."
            )
        return found.security, found.fingerprint

    async def _connect(self, security: str, pin: str) -> GuacdConnection:
        target, timeout = self.grant.target, self._settings.target_connect_timeout_seconds
        domain, username = split_domain(self.grant.account_username)
        return await GuacdConnection.open(
            self._settings.guacd_host,
            self._settings.guacd_port,
            protocol="rdp",
            params={
                "hostname": target.address,
                "port": str(target.port),
                "timeout": str(timeout),
                "username": username,
                "domain": domain,
                "password": self.grant.secret,
                "security": security,
                "ignore-cert": "false",
                "cert-fingerprints": rdp_tls.freerdp_fingerprint(pin),
                "resize-method": "display-update",
                "disable-copy": "true",
                "disable-paste": "true",
                "disable-audio": "true",
                "enable-font-smoothing": "true",
            },
            size=self._size,
            wait_seconds=timeout,
        )

    # ── Pumps ──

    async def _run_pumps(self) -> None:
        tasks = [
            asyncio.create_task(self._to_browser()),
            asyncio.create_task(self._to_target()),
            asyncio.create_task(self._ordered.wait()),
        ]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()  # raises what ended it
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _to_browser(self) -> None:
        limit = self._settings.desktop_recording_max_mb * 1_000_000
        while found := await self._guacd.read():
            for instruction in found:
                if instruction.opcode == "error" and len(instruction.args) > 1:
                    text, code = instruction.args[:2]
                    self._error = (text[:500], int(code) if code.isdigit() else SERVER_ERROR)
                    return
                if instruction.opcode == "disconnect":
                    return
            text = "".join(i.raw for i in found)
            self._from_target += len(text)
            self._recording.add(text)
            if self._recording.size > limit:
                raise _Failed("The recording reached its size limit. Connect again to go on.")
            await self._ws.send_text(text)

    async def _to_target(self) -> None:
        parser = InstructionParser()
        while True:
            try:
                text = await self._ws.receive_text()
            except (WebSocketDisconnect, KeyError):  # KeyError: a binary message
                return
            self._from_user += len(text)
            forward = []
            for instruction in parser.feed(text):
                if instruction.opcode == INTERNAL:
                    if instruction.args[:1] == ("ping",):
                        await self._ws.send_text(instruction.raw)
                elif instruction.opcode in ALLOWED:
                    forward.append(instruction.raw)
                    if instruction.opcode == "mouse":
                        self._recording.add(instruction.raw)
            if forward:
                await self._guacd.write("".join(forward))

    # ── Closing ──

    async def _send(self, text: str) -> None:
        async with asyncio.timeout(_SEND_SECONDS):
            await self._ws.send_text(text)

    async def _close(self, status: str, reason: str, code: int) -> None:
        if self._guacd is not None:
            self._guacd.close()
        recording: dict = {}
        if self._recording is not None:
            try:
                recording = await self._recording.close()
            except Exception:
                logger.exception("recording_close_failed", session_id=str(self.grant.session_id))
        try:
            await self.broker.finish(
                self.grant,
                status=status,
                reason=reason,
                recording_path=None,
                recording_sha256=recording.get("recording_sha256"),
                recording_bytes=recording.get("recording_bytes"),
                bytes_from_target=self._from_target,
                bytes_from_user=self._from_user,
                recording=recording.get("recording"),
            )
        except Exception:
            logger.exception("gateway_finish_failed", session_id=str(self.grant.session_id))
        await say_goodbye(self._ws, reason, code)


async def say_goodbye(ws: WebSocket, reason: str, code: int) -> None:
    """Tell the browser why, then close."""
    if ws.client_state != WebSocketState.CONNECTED:
        return
    with contextlib.suppress(Exception):
        async with asyncio.timeout(_SEND_SECONDS):
            await ws.send_text(encode("error", reason, code))
            await ws.close()
