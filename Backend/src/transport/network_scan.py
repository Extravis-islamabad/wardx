"""Find systems on a network: which addresses accept a connection on a few known ports.

A plain TCP connection per address and port, and on SSH the greeting the server sends by
itself. Nothing is sent, no login is tried.
"""

from __future__ import annotations

import asyncio
import ipaddress
from collections.abc import Iterable

from src.contracts.dto.discovery.discovery_dto import FoundDTO
from src.core.enums import Platform, Protocol

MAX_ADDRESSES = 2048
_AT_ONCE = 200
_CONNECT_SECONDS = 1.5
_GREETING_SECONDS = 3.0

# What answers on a port, as PAMX would add it.
KNOWN_PORTS: dict[int, tuple[Platform, Protocol]] = {
    22: (Platform.LINUX, Protocol.SSH),
    23: (Platform.GENERIC, Protocol.TELNET),
    636: (Platform.ACTIVE_DIRECTORY, Protocol.LDAPS),
    1433: (Platform.MSSQL, Protocol.DB),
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


async def _look(address: str, port: int) -> FoundDTO | None:
    try:
        async with asyncio.timeout(_CONNECT_SECONDS):
            reader, writer = await asyncio.open_connection(address, port)
    except (OSError, TimeoutError):
        return None
    greeting = ""
    try:
        if port not in KNOWN_PORTS or KNOWN_PORTS[port][1] == Protocol.SSH:
            async with asyncio.timeout(_GREETING_SECONDS):
                line = await reader.readline()
            greeting = "".join(c for c in line.decode("ascii", "replace") if c.isprintable())
    except (OSError, TimeoutError, ValueError):
        pass
    finally:
        writer.close()
    if port not in KNOWN_PORTS and not greeting.startswith("SSH-"):
        return None  # something else on a port only SSH was expected on
    platform, protocol = _platform(port, greeting)
    return FoundDTO(address, port, platform, protocol, detail=greeting[:200] or None)


async def scan(hosts: list[str], ports: Iterable[int]) -> list[FoundDTO]:
    slots = asyncio.Semaphore(_AT_ONCE)

    async def one(address: str, port: int) -> FoundDTO | None:
        async with slots:
            return await _look(address, port)

    found = await asyncio.gather(*(one(a, p) for a in hosts for p in ports))
    return [f for f in found if f is not None]
