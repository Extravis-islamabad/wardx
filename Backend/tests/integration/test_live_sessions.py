"""Watching sessions while they run, and telling the people in them something."""

from __future__ import annotations

import asyncio
import json

import pytest

from src.gateway.guac import MESSAGE, encode
from tests.conftest import DEVICE_USER
from tests.integration.approvals_support import run_sql
from tests.integration.safes_support import tag
from tests.integration.test_desktop import (  # noqa: F401 — fixtures
    _reset,
    _until,
    desk,
    guacd,
    make_desk,
)
from tests.integration.test_gateway import _connect, _latest_session, _read_until, _wait_closed
from tests.integration.test_rdp_client import _picture, _user_name
from tests.rdp_client import RdpClient

pytestmark = pytest.mark.asyncio(loop_scope="session")


class Watcher:
    def __init__(self, client, headers, session_id) -> None:
        self.client, self.headers, self.url = client, headers, f"/sessions/{session_id}"
        self.start, self.seen, self.state = 0, b"", ""

    async def begin(self, expect: int = 200) -> None:
        resp = await self.client.post(f"{self.url}/watch", headers=self.headers)
        assert resp.status_code == expect, resp.text

    async def look(self, expect: int = 200) -> str:
        resp = await self.client.get(
            f"{self.url}/live", headers=self.headers, params={"start": self.start}
        )
        assert resp.status_code == expect, resp.text
        if expect != 200:
            return resp.json()["error"]["message"]
        self.start = int(resp.headers["x-wardx-live-next"])
        self.state = resp.headers["x-wardx-live-state"]
        self.seen += resp.content
        return self.seen.decode()

    async def until(self, needle: str) -> str:
        async with asyncio.timeout(12):
            while needle not in (seen := await self.look()):  # noqa: ASYNC110
                await asyncio.sleep(0.2)
        return seen

    async def say(self, text: str, expect: int = 200) -> None:
        resp = await self.client.post(
            f"{self.url}/message", headers=self.headers, json={"text": text}
        )
        assert resp.status_code == expect, resp.text


async def test_a_terminal_is_watched_and_spoken_to(gateway, lab, client, admin, make_user):
    conn = await _connect(gateway, f"netops1%{DEVICE_USER}%fake-rtr", "User-Passw0rd-netops1")
    proc = await conn.create_process(term_type="xterm", term_size=(100, 30))
    await _read_until(proc.stdout, "fake-rtr# ")
    sid = (await _latest_session("netops1"))["id"]
    watcher = Watcher(client, admin, sid)
    assert "Start watching first" in await watcher.look(409)
    await watcher.begin()
    header = json.loads((await watcher.until("Session is recorded")).splitlines()[0])
    assert (header["width"], header["height"]) == (100, 30)
    proc.stdin.write("show version\r")
    await watcher.until("FakeOS 1.0")
    assert watcher.state == "live"

    await watcher.say("Please stop\x1b[2J\nnow")
    shown = await _read_until(proc.stdout, "now")
    assert "Message from admin: Please stop [2J now" in shown
    await watcher.until("Please stop")
    await watcher.say(" \n ", 422)

    # Auditors watch but do not speak; others do neither, not even in their own session.
    auditor = Watcher(client, await make_user(f"auditor-{tag()}", "auditor"), sid)
    await auditor.begin()
    await auditor.until("FakeOS 1.0")
    await auditor.say("Hello", 403)
    await Watcher(client, lab["user_headers"], sid).begin(403)

    # Who stopped looking begins again, on the record.
    await run_sql(
        "UPDATE access.session_watches SET last_seen_at = NOW() - INTERVAL '2 minutes' "
        "WHERE session_id = :s",
        s=sid,
    )
    await watcher.look(409)
    await watcher.begin()

    proc.stdin.write("exit\r")
    await asyncio.wait_for(proc.wait_closed(), 5)
    conn.close()
    await _wait_closed("netops1")
    await watcher.look()
    assert watcher.state == "ended"
    await watcher.begin(409)
    await watcher.say("Too late", 409)
    events = (
        await client.get("/audit/events", headers=admin, params={"action": "session.watch"})
    ).json()["data"]
    assert len([e for e in events if e["object_id"] == str(sid)]) == 3


async def test_a_long_session_comes_in_parts(gateway, lab, client, admin, monkeypatch):
    from src.services.sessions import live_session_service

    monkeypatch.setattr(live_session_service, "_PART_BYTES", 1)
    conn = await _connect(gateway, f"netops1%{DEVICE_USER}%fake-rtr", "User-Passw0rd-netops1")
    proc = await conn.create_process(term_type="xterm")
    await _read_until(proc.stdout, "fake-rtr# ")
    watcher = Watcher(client, admin, (await _latest_session("netops1"))["id"])
    await watcher.begin()
    for number in range(3):
        proc.stdin.write(f"show {number}\r")
        await _read_until(proc.stdout, "fake-rtr# ")
        await asyncio.sleep(1.2)
    await watcher.look()
    assert watcher.state == "more" and watcher.start == 1
    await watcher.until("show 2")
    conn.close()
    await _wait_closed("netops1")


async def test_a_desktop_is_watched_and_spoken_to(make_desk, client, admin):  # noqa: F811
    d = await make_desk()
    async with d.connect(await d.ticket()) as ws:
        seen = await _until(ws, "sync")
        watcher = Watcher(client, admin, seen[0][1])
        await watcher.begin()
        await watcher.until(encode("size", 0, 1024, 768))
        await watcher.say("Ten minutes left")
        last = (await _until(ws, "msg"))[-1]
        assert last[1:] == (str(MESSAGE), "admin: Ten minutes left")
        await watcher.until("Ten minutes left")
    assert (await d.session())["status"] == "closed"


async def test_a_message_appears_in_an_rdp_client(make_desk, guacd, client, admin):  # noqa: F811
    d = await make_desk()
    guacd.after_ready = _picture("green") + encode("sync", 1000)
    rdp = await RdpClient().open(d.node.rdp.port, await _user_name(d))
    await rdp.picture()
    from sqlalchemy import text

    from src.core.db import session_factory

    async with session_factory()() as s:
        sid = await s.scalar(
            text("SELECT id FROM access.sessions WHERE account_id = :a AND status = 'active'"),
            {"a": d.account["id"]},
        )
    await Watcher(client, admin, sid).say("Hello")
    assert await rdp.picture()  # painted again, with the message over it
    rdp.close()
    await d.session()
