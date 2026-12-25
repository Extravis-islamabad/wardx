"""One HTTPS POST to an address an administrator gave.

The certificate is always checked, redirects are not followed, and the host is resolved once
and connected to by that address, so it cannot turn into this machine in between. What the
other side answers is reduced to its status code.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import socket
import ssl
from collections.abc import Mapping
from urllib.parse import SplitResult, urlsplit

TIMEOUT = 10.0


class WebhookError(Exception):
    """Why a call failed; the message is user-facing and never holds the address's path."""


def parse(url: str) -> SplitResult:
    try:
        parts = urlsplit(url)
        port_ok = parts.port is None or parts.port > 0
    except ValueError as exc:
        raise WebhookError("This is not a web address") from exc
    if any(c.isspace() or not c.isprintable() or ord(c) > 126 for c in url) or not port_ok:
        raise WebhookError("This is not a web address")
    if parts.scheme != "https" or not parts.hostname:
        raise WebhookError("The address has to start with https://")
    if parts.username or parts.password:
        raise WebhookError("Leave user names and passwords out of the address")
    return parts


def refused(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified


async def resolve(host: str, port: int) -> str:
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise WebhookError(f"{host} was not found") from exc
    addresses = [item[4][0] for item in found]
    if not addresses or any(refused(a) for a in addresses):
        raise WebhookError(f"{host} leads to this server itself or to a reserved address")
    return addresses[0]


def _context() -> ssl.SSLContext:
    return ssl.create_default_context()


async def post(url: str, body: bytes) -> None:
    """Deliver ``body`` (JSON); returns when the other side answered 2xx."""
    status = await call(url, body, {"Content-Type": "application/json"})
    if not 200 <= status < 300:
        raise WebhookError(f"{parse(url).hostname} answered {status}")


async def call(url: str, body: bytes, headers: Mapping[str, str]) -> int:
    """The status the other side answered. ``headers`` are ours, never a person's."""
    parts = parse(url)
    host, port = parts.hostname, parts.port or 443
    try:
        async with asyncio.timeout(TIMEOUT):
            address = await resolve(host, port)
            return await _send(parts, address, port, body, headers)
    except TimeoutError as exc:
        raise WebhookError(f"{host} did not answer in time") from exc
    except ssl.SSLCertVerificationError as exc:
        raise WebhookError(f"The certificate of {host} is not trusted") from exc
    except (OSError, ssl.SSLError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as exc:
        raise WebhookError(f"{host} could not be reached ({type(exc).__name__})") from exc


async def _send(
    parts: SplitResult, address: str, port: int, body: bytes, headers: Mapping[str, str]
) -> int:
    reader, writer = await asyncio.open_connection(
        address, port, ssl=_context(), server_hostname=parts.hostname
    )
    try:
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        head = (
            f"POST {path} HTTP/1.1\r\nHost: {parts.netloc}\r\nUser-Agent: PAMX\r\n"
            + "".join(f"{name}: {value}\r\n" for name, value in headers.items())
            + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
        )
        writer.write(head.encode() + body)
        await writer.drain()
        words = (await reader.readuntil(b"\n")).split()
        if len(words) < 2 or not words[0].startswith(b"HTTP/") or not words[1].isdigit():
            raise WebhookError(f"{parts.hostname} did not answer like a web server")
        return int(words[1])
    finally:
        writer.close()
        with contextlib.suppress(OSError, ssl.SSLError, TimeoutError):
            await asyncio.wait_for(writer.wait_closed(), 2)
