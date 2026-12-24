"""The TLS certificate a SQL Server presents, read before any login.

SQL Server wraps the TLS handshake in its own packets, so it is done here in memory. Nothing
but the request for encryption is sent.
"""

from __future__ import annotations

import asyncio
import ssl
import struct

from src.transport.db_tls import NO_TLS
from src.transport.routeros_api import Unavailable, cert_fingerprint

_PRELOGIN, _REPLY = 0x12, 0x04
_LAST = 0x01
_ENCRYPTION, _END = 1, 0xFF
_ON, _REQUIRED = 1, 3
_CHUNK = 4000


def packet(kind: int, body: bytes, *, last: bool = True) -> bytes:
    return struct.pack(">BBHHBB", kind, _LAST if last else 0, len(body) + 8, 0, 1, 0) + body


def hello(encryption: int) -> bytes:
    """The PRELOGIN options: version, and whether to encrypt."""
    table = struct.pack(">BHHBHHB", 0, 11, 6, _ENCRYPTION, 17, 1, _END)
    return table + bytes(6) + bytes([encryption])


def encryption_of(body: bytes) -> int | None:
    at = 0
    while at + 5 <= len(body) and body[at] != _END:
        option, offset, length = struct.unpack_from(">BHH", body, at)
        if option == _ENCRYPTION and length and offset < len(body):
            return body[offset]
        at += 5
    return None


async def _read(reader: asyncio.StreamReader, kind: int) -> bytes:
    body, last = b"", False
    while not last:
        got, status, length = struct.unpack(">BBH4x", await reader.readexactly(8))
        if got != kind or length < 8:
            raise Unavailable("the server does not speak SQL Server's protocol")
        body += await reader.readexactly(length - 8)
        last = bool(status & _LAST)
    return body


async def _handshake(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> bytes:
    writer.write(packet(_PRELOGIN, hello(_ON)))
    if encryption_of(await _read(reader, _REPLY)) not in (_ON, _REQUIRED):
        raise Unavailable(NO_TLS)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE  # reading only: nothing is sent over this connection
    ctx.maximum_version = ssl.TLSVersion.TLSv1_2  # all this form of the protocol allows
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    tls = ctx.wrap_bio(incoming, outgoing)
    while True:
        try:
            tls.do_handshake()
            return tls.getpeercert(binary_form=True)
        except ssl.SSLWantReadError:
            data = outgoing.read()
            for at in range(0, len(data), _CHUNK):
                part = data[at : at + _CHUNK]
                writer.write(packet(_PRELOGIN, part, last=at + _CHUNK >= len(data)))
            incoming.write(await _read(reader, _PRELOGIN))


async def fetch_certificate(host: str, port: int, wait_seconds: float) -> tuple[str, str]:
    """(PEM, SHA-256 fingerprint) of the certificate presented now, for a person to compare."""
    writer = None
    try:
        async with asyncio.timeout(wait_seconds):
            reader, writer = await asyncio.open_connection(host, port)
            der = await _handshake(reader, writer)
    except TimeoutError as exc:
        raise Unavailable(f"{host}:{port} did not answer", timed_out=True) from exc
    except (OSError, EOFError) as exc:
        raise Unavailable(f"{host}:{port}: {exc}") from exc
    finally:
        if writer is not None:
            writer.close()
    return ssl.DER_cert_to_PEM_cert(der), cert_fingerprint(der)
