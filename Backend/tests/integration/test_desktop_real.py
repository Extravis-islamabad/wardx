"""Remote desktop against a real guacd and real RDP servers (CI; skipped without them).

WARDX_TEST_GUACD=host:port, WARDX_TEST_RDP=tls=host:port,nla=host:port, and
WARDX_TEST_RDP_PASSWORD for the user pamxdesk on both. WARDX_TEST_DESKTOP_DIR is a folder
that guacd (files/) and the desktop share with the test: the desktop writes what is on its
clipboard to ``pasted`` and copies what it finds in ``say``; it copies in.txt from the PAMX drive to
``drive`` and puts out.txt on it.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import os
import subprocess
import uuid
from pathlib import Path

import pytest

from src.gateway.guac import GuacdConnection, InstructionParser, encode
from src.gateway.shared_folder import SharedFolder
from src.gateway.transfers import ClipboardTransfers
from src.transport import rdp_tls

GUACD = os.environ.get("WARDX_TEST_GUACD", "")
HOSTS = dict(h.split("=") for h in os.environ.get("WARDX_TEST_RDP", "").split(",") if h)
PASSWORD = os.environ.get("WARDX_TEST_RDP_PASSWORD", "")
USER = "pamxdesk"
SHARED = os.environ.get("WARDX_TEST_DESKTOP_DIR", "")

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.skipif(not (GUACD and HOSTS), reason="needs a real guacd and RDP servers"),
]


async def _open(
    kind: str, *, password: str = PASSWORD, pin: str | None = None, transfers=frozenset()
):
    """guacd's connection, opened as the gateway opens it."""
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
    Grant.transfers = transfers
    session._folder = None
    if transfers:
        session._folder = SharedFolder(f"{SHARED}/files", uuid.uuid4())
        await session._folder.create()
    conn: GuacdConnection = await session._connect(found.security, pin or found.fingerprint)
    return conn, session._folder


async def _look(kind: str, *, password: str = PASSWORD, pin: str | None = None) -> list:
    """What guacd draws in the first seconds."""
    conn, _ = await _open(kind, password=password, pin=pin)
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


class _Browser:
    """Answers guacd as the browser does, and keeps the texts it is given."""

    def __init__(self, conn: GuacdConnection) -> None:
        self.conn = conn
        self.rules = ClipboardTransfers(frozenset({"paste", "copy"}))
        self.texts: list[bytes] = []
        self._text: str | None = None
        self.drawn = False
        self._running = asyncio.create_task(self._run())

    async def close(self) -> None:
        self.conn.close()
        self._running.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._running  # raises what went wrong in it

    async def _run(self) -> None:
        while got := await self.conn.read():
            for i in got:
                _, recorded = self.rules.from_target(i)
                if i.opcode in ("sync", "nop"):
                    await self.conn.write(i.raw)
                    self.drawn = True
                elif i.opcode == "clipboard":
                    self._text = i.args[0]
                    self.texts.append(b"")
                    await self.conn.write(encode("ack", self._text, "Ready", 0))
                elif i.opcode == "blob" and i.args[0] == self._text:
                    assert not recorded
                    self.texts[-1] += base64.b64decode(i.args[1])
                    await self.conn.write(encode("ack", self._text, "OK", 0))
                elif i.opcode == "end" and i.args[0] == self._text:
                    self._text = None

    async def paste(self, text: bytes) -> None:
        sent = (("clipboard", 0, "text/plain"), ("blob", 0, base64.b64encode(text).decode()))
        for i in InstructionParser().feed("".join(encode(*e) for e in (*sent, ("end", 0)))):
            onward, _ = self.rules.from_user(i)
            assert onward, i.raw
            await self.conn.write(onward)


async def _soon(find, seconds: float = 15):
    async with asyncio.timeout(seconds):
        while not find():  # noqa: ASYNC110 — files and lists, not events
            await asyncio.sleep(0.2)


@pytest.mark.skipif(not SHARED, reason="needs a folder shared with guacd and the desktop")
async def test_texts_and_files_cross_a_real_desktop():
    everything = frozenset({"paste", "copy", "upload", "download"})
    conn, folder = await _open("tls", transfers=everything)
    browser = _Browser(conn)
    mark = uuid.uuid4().hex.encode()  # a desktop may still hold the texts of an earlier run
    pasted, say, drive = (Path(SHARED, n) for n in ("pasted", "say", "drive"))
    try:
        await _soon(lambda: browser.drawn)
        await asyncio.sleep(3)  # the desktop's clipboard service starts with its session
        await browser.paste(b"from the browser " + mark)
        await _soon(lambda: pasted.exists() and pasted.read_bytes() == b"from the browser " + mark)
        await asyncio.to_thread(say.write_bytes, b"from the desktop " + mark)
        await _soon(lambda: any(b"from the desktop " + mark in t for t in browser.texts))
        # What the gateway puts on the drive is what the desktop reads there, and back.
        await asyncio.to_thread((folder.path / "in.txt").write_bytes, b"for the desktop " + mark)
        await _soon(lambda: drive.exists() and b"for the desktop " + mark in drive.read_bytes())
        await _soon(lambda: (folder.path / "out.txt").exists())
    finally:
        await browser.close()
        await folder.remove()
    assert not list(Path(SHARED, "files").iterdir())  # noqa: ASYNC240
