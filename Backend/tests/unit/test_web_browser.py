"""Which hosts a web session may reach, and what a target's sign-in settings may be."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.contracts.schemas.requests.inventory.target_requests import WebLogin
from src.core.config import Settings

_FILE = Path(__file__).resolve().parents[3] / "Browser" / "pamx_browser" / "proxy.py"
_spec = importlib.util.spec_from_file_location("pamx_browser_proxy", _FILE)
proxy = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(proxy)

TARGET = ("fw1.example.com", 8443)
EXTRA = ["login.example.net", "*.cdn.example.net"]


@pytest.mark.parametrize(
    ("host", "port", "allowed"),
    [
        ("fw1.example.com", 8443, True),
        ("FW1.example.com.", 8443, True),
        ("fw1.example.com", 443, False),  # only the target's own port
        ("login.example.net", 443, True),
        ("login.example.net", 22, False),
        ("a.b.cdn.example.net", 443, True),
        ("cdn.example.net", 443, False),
        ("evilcdn.example.net", 443, False),
        ("login.example.net.evil.test", 443, False),
        ("db", 5432, False),
    ],
)
def test_hosts(host, port, allowed):
    assert proxy.host_allowed(host, port, TARGET, EXTRA) is allowed


@pytest.mark.parametrize(
    ("address", "allowed"),
    [
        ("192.168.10.1", True),
        ("2001:db8::1", True),
        ("127.0.0.1", False),
        ("::1", False),
        ("::ffff:127.0.0.1", False),
        ("169.254.169.254", False),
        ("fe80::1%eth0", False),
        ("0.0.0.0", False),  # noqa: S104 - an address that must be refused
        ("224.0.0.1", False),
    ],
)
def test_addresses(address, allowed):
    assert proxy.address_allowed(address) is allowed


async def test_a_host_in_a_site_is_reached_through_the_gateway():
    async def inside(reader, writer):
        writer.write(b"inside")
        writer.close()

    server = await asyncio.start_server(inside, "127.0.0.1", 0)
    way = list(server.sockets[0].getsockname())
    ways = proxy.SessionProxy(TARGET, EXTRA, {"fw1.example.com:8443": way})
    reader, writer = await ways._reach("FW1.example.com", 8443)
    assert await reader.read(-1) == b"inside"
    writer.close()
    server.close()


@pytest.mark.parametrize(
    "bad",
    [
        {"path": "login"},
        {"path": "/a b"},
        {"path": "/\n"},
        {"hosts": ["https://x.test"]},
        {"hosts": ["*"]},
        {"hosts": ["*.com:443"]},
        {"other": 1},
    ],
)
def test_bad_sign_in_settings(bad):
    with pytest.raises(ValidationError):
        WebLogin(**bad)


def test_what_can_be_opened():
    assert Settings(guacd_host="").screen_protocols == frozenset()
    assert Settings(guacd_host="g", browser_host="").screen_protocols == {"rdp"}
    assert Settings(guacd_host="g", browser_host="b").screen_protocols == {"rdp", "https"}
    assert Settings(guacd_host="", browser_host="b").screen_protocols == frozenset()
