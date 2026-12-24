"""Remote desktop against a real guacd and real RDP servers (CI; skipped without them).

WARDX_TEST_GUACD=host:port, WARDX_TEST_RDP=tls=host:port,nla=host:port, and
WARDX_TEST_RDP_PASSWORD for the user pamxdesk on both.
"""

from __future__ import annotations

import asyncio
import os
import subprocess

import pytest

from src.gateway.guac import GuacdConnection, encode
from src.transport import rdp_tls

GUACD = os.environ.get("WARDX_TEST_GUACD", "")
HOSTS = dict(h.split("=") for h in os.environ.get("WARDX_TEST_RDP", "").split(",") if h)
PASSWORD = os.environ.get("WARDX_TEST_RDP_PASSWORD", "")
USER = "pamxdesk"

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.skipif(not (GUACD and HOSTS), reason="needs a real guacd and RDP servers"),
]


async def _look(kind: str, *, password: str = PASSWORD, pin: str | None = None) -> list:
    """What guacd draws in the first seconds, opened as the gateway opens it."""
    from src.core.config import Settings
    from src.gateway.desktop import DesktopSession

    host, port = HOSTS[kind].split(":")
    found = await rdp_tls.probe(host, int(port), 8)
    assert found.security == kind
    guacd_host, guacd_port = GUACD.split(":")

    class Target:
        address = host

    Target.port = int(port)

    class Grant:
        account_username = USER
        secret = password
        target = Target

    session = DesktopSession.__new__(DesktopSession)
    session.grant = Grant
    session._settings = Settings(guacd_host=guacd_host, guacd_port=int(guacd_port))
    session._size = (1024, 768, 96)
    session._near = Target
    conn: GuacdConnection = await session._connect(found.security, pin or found.fingerprint)
    seen = []
    try:
        async with asyncio.timeout(12):
            while got := await conn.read():
                seen += got
                for i in got:
                    if i.opcode == "sync":  # what the browser answers
                        await conn.write(encode("sync", i.args[0]))
                if any(i.opcode in ("error", "disconnect") for i in got):
                    break
    except TimeoutError:
        pass
    finally:
        conn.close()
    return seen


def _errors(seen: list) -> list:
    return [i.args for i in seen if i.opcode == "error"]


@pytest.mark.parametrize("kind", ["tls", "nla"])
async def test_the_desktop_is_drawn(kind):
    looking = asyncio.create_task(_look(kind))
    logged_in = False
    while not looking.done():
        await asyncio.sleep(1)
        shown = await asyncio.to_thread(
            subprocess.run, ["pgrep", "-u", USER, "xterm"], capture_output=True
        )
        logged_in = logged_in or shown.returncode == 0
    seen = await looking
    assert _errors(seen) == []
    drawn = [i.opcode for i in seen]
    assert "img" in drawn and "blob" in drawn and "sync" in drawn
    assert PASSWORD not in "".join(i.raw for i in seen)
    if kind == "tls":  # xrdp also draws when a login fails; the user's program proves it
        assert logged_in


async def test_a_wrong_password_is_reported():
    seen = await _look("nla", password="not-the-password")  # noqa: S106
    [(message, code)] = _errors(seen)
    assert int(code) in (0x0301, 0x0303, 0x0207), message


@pytest.mark.parametrize("kind", ["tls", "nla"])
async def test_guacd_refuses_a_certificate_other_than_the_pin(kind):
    seen = await _look(kind, pin=":".join(["AB"] * 32))
    assert _errors(seen) and not [i for i in seen if i.opcode == "img"]
