"""Syslog over UDP, TCP (RFC 6587) and TLS (RFC 5425).

Syslog has no receipts. Over TCP and TLS PAMX ends the connection after each lot and waits for
the other side to do the same, so that a server that went away in between is noticed and the lot
is sent again. Over UDP nothing is ever noticed.
"""

from __future__ import annotations

import asyncio
import contextlib
import ssl

from src.transport import webhook

TIMEOUT = 20.0
_GOODBYE = 5.0
# A datagram longer than this is likely to be cut or dropped on the way.
_DATAGRAM = 8000


class SyslogError(Exception):
    """Why sending failed; user-facing."""


def tls_context(ca_pem: str | None) -> ssl.SSLContext:
    try:
        return ssl.create_default_context(cadata=ca_pem or None)
    except (ssl.SSLError, ValueError) as exc:
        raise SyslogError("The certificate authority is not a valid PEM") from exc


def cut(message: bytes) -> bytes:
    """Short enough for a datagram, and still UTF-8."""
    return message[:_DATAGRAM].decode("utf-8", "ignore").encode()


async def send(
    messages: list[bytes],
    *,
    host: str,
    port: int,
    transport: str,
    counted: bool = False,
    ca_pem: str | None = None,
) -> None:
    context = tls_context(ca_pem) if transport == "tls" else None
    try:
        async with asyncio.timeout(TIMEOUT):
            address = await webhook.resolve(host, port)
            if transport == "udp":
                await _datagrams(messages, address, port)
            else:
                framed = [(b"%d " % len(m) + m) if counted else m + b"\n" for m in messages]
                await _stream(framed, address, port, context, host if context else None)
    except webhook.WebhookError as exc:
        raise SyslogError(str(exc)) from exc
    except TimeoutError as exc:
        raise SyslogError(f"{host} did not answer in time") from exc
    except ssl.SSLCertVerificationError as exc:
        raise SyslogError(f"The certificate of {host} is not trusted") from exc
    except (OSError, ssl.SSLError) as exc:
        raise SyslogError(f"{host}:{port} could not be reached ({type(exc).__name__})") from exc


async def _datagrams(messages: list[bytes], address: str, port: int) -> None:
    loop = asyncio.get_running_loop()
    way, _ = await loop.create_datagram_endpoint(
        asyncio.DatagramProtocol, remote_addr=(address, port)
    )
    try:
        for number, message in enumerate(messages, 1):
            way.sendto(cut(message))
            if number % 50 == 0:
                await asyncio.sleep(0.01)  # do not run over the receiver's buffer
    finally:
        way.close()


async def _stream(
    framed: list[bytes],
    address: str,
    port: int,
    context: ssl.SSLContext | None,
    server_name: str | None,
) -> None:
    reader, writer = await asyncio.open_connection(
        address, port, ssl=context, server_hostname=server_name
    )
    try:
        for part in framed:
            writer.write(part)
            await writer.drain()
        if writer.can_write_eof():
            writer.write_eof()
            # A reset raises: something was not read. Silence is a server that never closes.
            with contextlib.suppress(TimeoutError):
                async with asyncio.timeout(_GOODBYE):
                    while await reader.read(4096):
                        pass
    finally:
        writer.close()
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(_GOODBYE):
                await writer.wait_closed()
