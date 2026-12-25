"""HTTPS to one system whose certificate is pinned, for the drivers that speak web services."""

from __future__ import annotations

import asyncio
import ssl
from collections.abc import Mapping
from dataclasses import dataclass

import urllib3

_LIMIT = 8 * 1024 * 1024


class Lost(Exception):
    """No answer. ``sent``: the request may have arrived."""

    def __init__(self, message: str, *, sent: bool) -> None:
        super().__init__(message)
        self.sent = sent


@dataclass(frozen=True)
class Answer:
    status: int
    headers: Mapping[str, str]
    body: bytes
    cookies: tuple[str, ...]


class PinnedHttp:
    def __init__(
        self, host: str, port: int, context: ssl.SSLContext, *, connect: float, read: float
    ) -> None:
        self._pool = urllib3.HTTPSConnectionPool(
            host,
            port,
            maxsize=1,
            ssl_context=context,
            # Identity is the pinned certificate, not a host name.
            assert_hostname=False,
            timeout=urllib3.Timeout(connect=connect, read=read),
        )

    async def send(
        self, method: str, path: str, headers: Mapping[str, str], body: bytes = b""
    ) -> Answer:
        """Lost when nothing usable came back. Follows no redirects."""
        return await asyncio.to_thread(self._send, method, path, headers, body)

    def _send(self, method: str, path: str, headers: Mapping[str, str], body: bytes) -> Answer:
        try:
            answer = self._pool.request(
                method, path, body=body, headers=headers,
                retries=False, redirect=False, preload_content=False,
            )  # fmt: skip
            try:
                data = answer.read(_LIMIT + 1, decode_content=True)
            finally:
                answer.release_conn()
        except urllib3.exceptions.SSLError as exc:
            raise Lost(str(exc), sent=False) from exc
        except (
            urllib3.exceptions.NewConnectionError,
            urllib3.exceptions.ConnectTimeoutError,
        ) as exc:
            raise Lost("it could not be reached", sent=False) from exc
        except urllib3.exceptions.HTTPError as exc:
            raise Lost(f"it did not answer ({type(exc).__name__})", sent=True) from exc
        if len(data) > _LIMIT:
            raise Lost("its answer was too long", sent=True)
        cookies = tuple(c.split(";")[0] for c in answer.headers.getlist("Set-Cookie"))
        return Answer(answer.status, answer.headers, data, cookies)

    async def close(self) -> None:
        await asyncio.to_thread(self._pool.close)


def certificate_problem(exc: BaseException | None) -> str | None:
    """Why the certificate was refused, when that is what is behind ``exc``."""
    while exc is not None:
        if isinstance(exc, ssl.SSLCertVerificationError):
            return exc.verify_message
        exc = exc.__cause__ or exc.__context__
    return None
