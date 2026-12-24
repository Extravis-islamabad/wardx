"""Find systems on a network: which addresses accept a connection on a few known ports.

A plain TCP connection per address and port, and on SSH the greeting the server sends by
itself. Nothing is sent (in a site, a service's opening line where it waits for one), and no
login is tried.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import ssl
import uuid
from collections.abc import Iterable

import asyncssh

from src.contracts.dto.discovery.discovery_dto import FoundDTO
from src.core.enums import Platform, Protocol
from src.transport import db_tls, rdp_tls
from src.transport.sites import check, dial
from src.transport.tds_tls import hello, packet

MAX_ADDRESSES = 2048
_AT_ONCE = 200
_CONNECT_SECONDS = 1.5
_GREETING_SECONDS = 3.0
_ANSWER_SECONDS = 3.0

# What answers on a port, as PAMX would add it.
KNOWN_PORTS: dict[int, tuple[Platform, Protocol]] = {
    22: (Platform.LINUX, Protocol.SSH),
    23: (Platform.GENERIC, Protocol.TELNET),
    636: (Platform.ACTIVE_DIRECTORY, Protocol.LDAPS),
    1433: (Platform.MSSQL, Protocol.DB),
    2484: (Platform.ORACLE, Protocol.DB),
    3306: (Platform.MYSQL, Protocol.DB),
    3389: (Platform.WINDOWS, Protocol.RDP),
    5432: (Platform.POSTGRESQL, Protocol.DB),
    5900: (Platform.GENERIC, Protocol.VNC),
}
_SSH_GREETINGS = (
    ("cisco", Platform.CISCO_IOS),
    ("rosssh", Platform.MIKROTIK_ROUTEROS),
    ("huawei", Platform.HUAWEI_VRP),
    ("comware", Platform.H3C_COMWARE),
    ("for_windows", Platform.WINDOWS),
    ("openssh", Platform.LINUX),
    ("dropbear", Platform.LINUX),
)


class RangeRefused(ValueError):
    """The ranges cannot be scanned; the message is user-facing."""


def addresses(cidrs: Iterable[str]) -> list[str]:
    """Every host address of the ranges, or RangeRefused."""
    out: dict[str, None] = {}
    for cidr in cidrs:
        try:
            network = ipaddress.ip_network(cidr.strip(), strict=False)
        except ValueError as exc:
            raise RangeRefused(f"'{cidr}' is not an address or a range like 10.1.0.0/24") from exc
        if network.is_loopback or network.is_link_local or network.is_multicast:
            raise RangeRefused(f"{cidr} is not a network of systems")
        if network.num_addresses > MAX_ADDRESSES + 2:
            raise RangeRefused(
                f"{cidr} holds {network.num_addresses} addresses; one source scans at most "
                f"{MAX_ADDRESSES}. Split it over several sources."
            )
        out.update(dict.fromkeys(str(host) for host in network.hosts()))
    if len(out) > MAX_ADDRESSES:
        raise RangeRefused(f"One source scans at most {MAX_ADDRESSES} addresses, not {len(out)}")
    return list(out)


def _platform(port: int, greeting: str) -> tuple[Platform, Protocol]:
    if greeting.startswith("SSH-"):
        low = greeting.lower()
        found = next((p for word, p in _SSH_GREETINGS if word in low), Platform.GENERIC)
        return found, Protocol.SSH
    return KNOWN_PORTS.get(port, (Platform.GENERIC, Protocol.SSH))


def _tls_hello() -> bytes:
    out = ssl.MemoryBIO()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    with contextlib.suppress(ssl.SSLWantReadError):
        ctx.wrap_bio(ssl.MemoryBIO(), out).do_handshake()
    return out.read()


async def _answers(port: int, reader, writer) -> bool:
    """Through a site's engine every connection seems to open; only an answer shows that
    something is there. Services that wait for the other side get their protocol's first line."""
    first = {
        636: _tls_hello,
        2484: _tls_hello,
        1433: lambda: packet(0x12, hello(1)),
        3389: lambda: rdp_tls.REQUEST,
    }
    first[5432] = lambda: db_tls.PG_SSL_REQUEST
    if port in first:
        writer.write(first[port]())
    try:
        async with asyncio.timeout(_ANSWER_SECONDS):
            return bool(await reader.read(1))
    except (OSError, TimeoutError, asyncssh.Error):
        return False


async def _look(address: str, port: int, site_id: uuid.UUID | None) -> FoundDTO | None:
    try:
        if site_id is None:
            async with asyncio.timeout(_CONNECT_SECONDS):
                reader, writer = await asyncio.open_connection(address, port)
        else:
            reader, writer = await dial(site_id, address, port)
    except (OSError, TimeoutError):
        return None
    greeting = ""
    greets = port not in KNOWN_PORTS or KNOWN_PORTS[port][1] == Protocol.SSH
    try:
        if site_id is not None and not greets and not await _answers(port, reader, writer):
            return None
        if greets:
            async with asyncio.timeout(_GREETING_SECONDS):
                line = await reader.readline()
            greeting = "".join(c for c in line.decode("ascii", "replace") if c.isprintable())
    except (OSError, TimeoutError, ValueError, asyncssh.Error):
        pass
    finally:
        writer.close()
    if greets and site_id is not None and not greeting:
        return None
    if port not in KNOWN_PORTS and not greeting.startswith("SSH-"):
        return None  # something else on a port only SSH was expected on
    platform, protocol = _platform(port, greeting)
    return FoundDTO(address, port, platform, protocol, detail=greeting[:200] or None)


async def scan(
    hosts: list[str], ports: Iterable[int], site_id: uuid.UUID | None = None
) -> list[FoundDTO]:
    """SiteOffline when the ranges are in a site no engine leads to."""
    if site_id is not None:
        await check(site_id)
    slots = asyncio.Semaphore(_AT_ONCE)

    async def one(address: str, port: int) -> FoundDTO | None:
        async with slots:
            return await _look(address, port, site_id)

    found = await asyncio.gather(*(one(a, p) for a in hosts for p in ports))
    return [f for f in found if f is not None]
