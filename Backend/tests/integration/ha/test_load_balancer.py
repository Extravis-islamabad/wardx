"""The gateway behind a load balancer: whose address it goes by (src/gateway/balancer.py)."""

from __future__ import annotations

import asyncio
import ipaddress
import socket

import asyncssh
import pytest

from src.gateway.balancer import BadHeader, real_address
from src.gateway.server import Gateway
from tests.conftest import DEVICE_USER
from tests.integration.ha.ha_support import scalar

pytestmark = pytest.mark.asyncio(loop_scope="session")

V2 = b"\r\n\r\n\x00\r\nQUIT\n"


def _v2(address: str, command: int = 0x21) -> bytes:
    ip = ipaddress.ip_address(address)
    family = 0x11 if ip.version == 4 else 0x21
    body = ip.packed * 2 + b"\x01\x02\x08\xae" + b"\x04\x00\x01x"  # ports, and an extra field
    return V2 + bytes([command, family]) + len(body).to_bytes(2, "big") + body


async def _read(data: bytes, peer: str = "10.0.0.9") -> tuple[str, bytes]:
    reader = asyncio.StreamReader()
    reader.feed_data(data)
    reader.feed_eof()
    found = await real_address(peer, ["10.0.0.0/24"], reader.readexactly)
    return found, await reader.read()


async def test_reading_the_header():
    assert await _read(b"PROXY TCP4 192.0.2.7 10.0.0.1 5 2222\r\nSSH") == ("192.0.2.7", b"SSH")
    assert await _read(b"PROXY TCP6 2001:db8::1 ::1 5 2222\r\nSSH") == ("2001:db8::1", b"SSH")
    assert await _read(_v2("192.0.2.7") + b"SSH") == ("192.0.2.7", b"SSH")
    assert await _read(_v2("2001:db8::1") + b"SSH") == ("2001:db8::1", b"SSH")
    # The balancer itself, checking.
    assert await _read(b"PROXY UNKNOWN\r\n") == ("10.0.0.9", b"")
    assert await _read(_v2("192.0.2.7", command=0x20)) == ("10.0.0.9", b"")
    # Anyone else cannot choose an address: nothing of what they send is read as one.
    sent = b"PROXY TCP4 192.0.2.7 10.0.0.1 5 2222\r\n"
    assert await _read(sent, peer="203.0.113.5") == ("203.0.113.5", sent)
    for wrong in (
        b"SSH-2.0-OpenSSH_9.6\r\n",
        b"PROXY TCP4 nonsense 10.0.0.1 5 2222\r\n",
        b"PROXY TCP4 " + b"1" * 200,
        V2 + b"\x31\x11\x00\x00",
        V2 + b"\x21\x11\x00\x02ab",
        V2 + b"\x21\x11\xff\xff",
    ):
        with pytest.raises(BadHeader):
            await _read(wrong)


async def _ssh(port: int, header: bytes) -> asyncssh.SSHClientConnection:
    sock = socket.create_connection(("127.0.0.1", port))
    sock.sendall(header)
    sock.setblocking(False)
    return await asyncssh.connect(
        sock=sock,
        username=f"netops1%{DEVICE_USER}%fake-rtr",
        password="User-Passw0rd-netops1",
        known_hosts=None,
        client_keys=None,
        agent_path=None,
        config=None,
        preferred_auth="password",
    )


async def test_people_come_from_their_own_address(gateway, lab):
    node = Gateway(
        gateway.settings.model_copy(
            update={"gateway_node": "gw-behind", "load_balancers": ["127.0.0.0/8"]}
        )
    )
    await node.start()
    try:
        for header, address in (
            (b"PROXY TCP4 198.51.100.21 127.0.0.1 5 2222\r\n", "198.51.100.21"),
            (_v2("198.51.100.22"), "198.51.100.22"),
        ):
            conn = await _ssh(node.port, header)
            proc = await conn.create_process(term_type="xterm", term_size=(100, 30))
            assert await asyncio.wait_for(proc.stdout.read(200), 10)
            conn.close()
            await conn.wait_closed()
            assert await scalar("SELECT count(*) FROM audit.events WHERE source_ip = :a", a=address)
        with pytest.raises((asyncssh.Error, OSError)):
            await _ssh(node.port, b"")  # a balancer without the header
        socket.create_connection(("127.0.0.1", node.port)).close()  # only looking
    finally:
        await node.stop()
