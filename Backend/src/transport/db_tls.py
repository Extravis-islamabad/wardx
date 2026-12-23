"""The TLS certificate a database server or domain controller presents, read before any login.

PostgreSQL and MySQL both start in the clear and switch to TLS on request, so the
certificate cannot be read with a plain TLS handshake. Nothing but that request is sent.
"""

from __future__ import annotations

import asyncio
import ssl
import struct
from collections.abc import Awaitable, Callable

from src.transport.routeros_api import Unavailable, cert_fingerprint

NO_TLS = "the server does not offer TLS"
Preface = Callable[[asyncio.StreamReader, asyncio.StreamWriter], Awaitable[None]]

_PG_SSL_REQUEST = struct.pack("!ii", 8, 80877103)
_MYSQL_SSL = 0x0800
# PROTOCOL_41 | SSL | SECURE_CONNECTION
_MYSQL_FLAGS = 0x0200 | _MYSQL_SSL | 0x8000


async def postgresql_preface(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    writer.write(_PG_SSL_REQUEST)
    await writer.drain()
    if await reader.readexactly(1) != b"S":
        raise Unavailable(NO_TLS)


async def mysql_preface(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    head = await reader.readexactly(4)
    greeting = await reader.readexactly(int.from_bytes(head[:3], "little"))
    if greeting[:1] != b"\x0a":  # an error packet: this host is blocked, or too many connections
        text = greeting[3:].decode("utf-8", "replace") if greeting[:1] == b"\xff" else "no greeting"
        raise Unavailable(f"the server answered: {text[:200]}")
    # version \0, thread id (4), salt (8), filler (1), then the low half of the capabilities
    at = greeting.index(b"\0", 1) + 1 + 4 + 8 + 1
    if not int.from_bytes(greeting[at : at + 2], "little") & _MYSQL_SSL:
        raise Unavailable(NO_TLS)
    body = struct.pack("<IIB23s", _MYSQL_FLAGS, 1 << 24, 45, b"")
    writer.write(len(body).to_bytes(3, "little") + bytes([head[3] + 1]) + body)
    await writer.drain()


async def fetch_certificate(
    preface: Preface | None, host: str, port: int, wait_seconds: float
) -> tuple[str, str]:
    """(PEM, SHA-256 fingerprint) of the certificate presented now, for a person to compare."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # reading only: nothing is sent over this connection
    writer = None
    try:
        async with asyncio.timeout(wait_seconds):
            reader, writer = await asyncio.open_connection(host, port)
            if preface is not None:
                await preface(reader, writer)
            await writer.start_tls(ctx)
            der = writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
    except TimeoutError as exc:
        raise Unavailable(f"{host}:{port} did not answer", timed_out=True) from exc
    except (OSError, EOFError, ValueError) as exc:
        raise Unavailable(f"{host}:{port}: {exc}") from exc
    finally:
        if writer is not None:
            writer.close()
    return ssl.DER_cert_to_PEM_cert(der), cert_fingerprint(der)
