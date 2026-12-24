"""The browser service (Browser/ in this repository): a browser that signs in to a site.

One connection is one browser: closing it ends the browser. The service is handed the password
in the clear, so like guacd it is reached over a private network only.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import ssl
from dataclasses import dataclass, field

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from src.transport.routeros_api import Unavailable

_LINE = 65536


@dataclass(frozen=True)
class WebRequest:
    url: str
    username: str
    password: str
    size: tuple[int, int]
    hosts: list[str]
    selectors: dict[str, str]
    # The one certificate to accept although no authority vouches for it.
    spki: str | None = None
    # In a site: "host:port" -> the address and port that lead there.
    via: dict[str, list] = field(default_factory=dict)

    def encode(self) -> bytes:
        return json.dumps(self.__dict__).encode() + b"\n"


class BrowserConnection:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader = reader
        self._writer = writer
        self.port = 0
        self.password = ""
        self.signed_in = False

    @classmethod
    async def open(
        cls, host: str, port: int, request: WebRequest, wait_seconds: float
    ) -> BrowserConnection:
        """A browser that is on the site, signed in as far as that worked."""
        writer = None
        try:
            async with asyncio.timeout(wait_seconds):
                reader, writer = await asyncio.open_connection(host, port, limit=_LINE)
                writer.write(request.encode())
                await writer.drain()
                said = json.loads(await reader.readline() or b"{}")
        except (OSError, TimeoutError, ValueError) as exc:
            if writer is not None:
                writer.close()
            raise Unavailable("the browser service did not answer") from exc
        except asyncio.CancelledError:
            if writer is not None:
                writer.close()
            raise
        if said.get("state") != "ready":
            writer.close()
            raise Unavailable(said.get("reason") or "the browser service had an error")
        found = cls(reader, writer)
        found.port, found.password = said["port"], said["password"]
        found.signed_in = said["signed_in"]
        return found

    async def ended(self) -> None:
        """Returns when the browser was closed from inside."""
        with contextlib.suppress(OSError, ValueError):
            await self._reader.readline()

    def close(self) -> None:
        self._writer.close()


async def trusted_by_authorities(host: str, port: int, wait_seconds: float, name: str) -> bool:
    """Whether the site's certificate is good by itself: from a known authority, for this name."""
    writer = None
    try:
        async with asyncio.timeout(wait_seconds):
            _, writer = await asyncio.open_connection(
                host, port, ssl=ssl.create_default_context(), server_hostname=name
            )
        return True
    except (ssl.SSLError, ValueError):
        return False
    except (OSError, TimeoutError) as exc:
        raise Unavailable(str(exc) or "no answer") from exc
    finally:
        if writer is not None:
            writer.close()


def key_pin(pem: str) -> str:
    """The hash of a certificate's public key, as Chromium wants it."""
    key = x509.load_pem_x509_certificate(pem.encode()).public_key()
    data = key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    return base64.b64encode(hashlib.sha256(data).digest()).decode()
