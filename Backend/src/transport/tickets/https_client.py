"""HTTPS calls to a ticket system at an address an administrator gave.

As with web calls (src/transport/webhook.py): the certificate is always checked, redirects are
not followed, and the host is resolved once and connected to by that address.
"""

from __future__ import annotations

import asyncio
import json
import ssl
from typing import Any

import urllib3

from src.transport import webhook

TIMEOUT = 10.0
_LIMIT = 2_000_000


class TicketSystemError(Exception):
    """The system could not be asked; the message is user-facing."""


class UnknownNumber(TicketSystemError):
    """The system keeps no tickets with numbers like this."""


class HttpsClient:
    def __init__(self, base_url: str, ca_pem: str | None = None) -> None:
        try:
            self._parts = webhook.parse(base_url)
        except webhook.WebhookError as exc:
            raise TicketSystemError(str(exc)) from exc
        self._ca = ca_pem

    @property
    def host(self) -> str:
        return self._parts.hostname

    def context(self) -> ssl.SSLContext:
        try:
            return ssl.create_default_context(cadata=self._ca or None)
        except (ssl.SSLError, ValueError) as exc:
            raise TicketSystemError("The certificate authority is not a valid PEM") from exc

    async def call(
        self,
        method: str,
        path: str,
        headers: dict[str, str],
        body: bytes | None = None,
        *,
        patience: float = TIMEOUT,
    ) -> tuple[int, bytes]:
        port = self._parts.port or 443
        context = self.context()
        try:
            async with asyncio.timeout(patience):
                address = await webhook.resolve(self.host, port)
                return await asyncio.to_thread(
                    self._send, address, port, context, method, path, headers, body, patience
                )
        except webhook.WebhookError as exc:
            raise TicketSystemError(str(exc)) from exc
        except TimeoutError as exc:
            raise TicketSystemError(f"{self.host} did not answer in time") from exc
        except urllib3.exceptions.SSLError as exc:
            raise TicketSystemError(f"The certificate of {self.host} is not trusted") from exc
        except urllib3.exceptions.HTTPError as exc:
            raise TicketSystemError(
                f"{self.host} could not be reached ({type(exc).__name__})"
            ) from exc

    def _send(
        self, address, port, context, method, path, headers, body, patience
    ) -> tuple[int, bytes]:
        with urllib3.HTTPSConnectionPool(
            address,
            port,
            ssl_context=context,
            server_hostname=self.host,
            assert_hostname=self.host,
        ) as pool:
            answer = pool.urlopen(
                method,
                self._parts.path.rstrip("/") + path,
                headers={"Host": self._parts.netloc, "User-Agent": "PAMX", **headers},
                body=body,
                timeout=urllib3.Timeout(total=patience),
                retries=False,
                redirect=False,
                preload_content=False,
            )
            try:
                data = answer.read(_LIMIT + 1, decode_content=True)
            finally:
                answer.release_conn()
        if len(data) > _LIMIT:
            raise TicketSystemError(f"The answer of {self.host} is too long")
        return answer.status, data

    def checked(self, status: int, data: bytes) -> Any:
        """The JSON of a good answer."""
        if status in (401, 403):
            raise TicketSystemError(
                f"{self.host} refused the login, or it lacks rights there ({status})"
            )
        if not 200 <= status < 300:
            raise TicketSystemError(f"{self.host} answered {status}")
        if not data:
            return None
        try:
            return json.loads(data)
        except ValueError as exc:
            raise TicketSystemError(f"{self.host} did not answer with JSON") from exc
