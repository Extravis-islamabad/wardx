"""Remote desktop end to end: browser -> gateway -> (fake) guacd, and the checks before it."""

from __future__ import annotations

import asyncio
import uuid

import pytest
import websockets
from sqlalchemy import text

from src.core.config import get_settings
from src.core.db import session_factory
from src.gateway.guac import InstructionParser, encode
from src.gateway.server import Gateway
from src.transport import rdp_tls
from tests.integration.fake_desktop import NLA, OLD, TLS, FakeGuacd, FakeRdpHost
from tests.integration.safes_support import ALL_PERMS, grant, me, new_account, new_safe, tag
from tests.integration.site_engine import SiteLab, needs_ssh
from tests.tls_support import make_cert

pytestmark = pytest.mark.asyncio(loop_scope="session")

RDP_DOOR = 3390
PASSWORD = "Desk-Top-Secret-9"  # gitleaks:allow


@pytest.fixture(scope="module")
async def guacd():
    fake = FakeGuacd()
    await fake.start()
    yield fake
    await fake.stop()


@pytest.fixture(autouse=True)
def _reset(guacd):
    fresh = FakeGuacd()
    guacd.connects.clear()
    guacd.received.clear()
    guacd.args, guacd.after_ready, guacd.hang_up = fresh.args, fresh.after_ready, False


@pytest.fixture(scope="module")
async def desk(gateway, guacd):
    """A second gateway node with remote desktop on; the API is told it is available."""
    get_settings().guacd_host = "127.0.0.1"
    get_settings().rdp_public_port = RDP_DOOR
    node = Gateway(
        gateway.settings.model_copy(
            update={
                "gateway_node": "desk-gw",
                "guacd_host": "127.0.0.1",
                "guacd_port": guacd.port,
                "desktop_port": 0,
                "rdp_public_port": RDP_DOOR,  # it listens on any free one
            }
        )
    )
    await node.start()
    yield node
    await node.stop()
    get_settings().guacd_host = ""
    get_settings().rdp_public_port = 0


class Desk:
    def __init__(self, client, admin, node, host: FakeRdpHost, account: dict, user: dict) -> None:
        self.client, self.admin, self.node = client, admin, node
        self.host, self.account, self.user = host, account, user

    async def ticket(self, headers: dict | None = None) -> str:
        resp = await self.client.post(
            f"/accounts/{self.account['id']}/desktop", headers=headers or self.user
        )
        assert resp.status_code == 200, resp.text
        return resp.json()["data"]["ticket"]

    def connect(self, ticket: str):
        return websockets.connect(
            f"ws://127.0.0.1:{self.node.desktop.port}/api/v1/sessions/desktop"
            f"?ticket={ticket}&width=1600&height=900&dpi=96",
            subprotocols=["guacamole"],
        )

    async def session(self) -> dict:
        """The account's latest session, once it is over."""
        for _ in range(60):
            async with session_factory()() as s:
                row = (
                    (
                        await s.execute(
                            text(
                                "SELECT * FROM access.sessions WHERE account_id = :a "
                                "ORDER BY started_at DESC LIMIT 1"
                            ),
                            {"a": self.account["id"]},
                        )
                    )
                    .mappings()
                    .one()
                )
            if row["status"] != "active":
                return dict(row)
            await asyncio.sleep(0.1)
        raise AssertionError("session did not end")


@pytest.fixture
async def make_desk(client, admin, make_user, desk):
    hosts = []

    async def _make(choice: int = NLA, username: str = "CORP\\ops", **account) -> Desk:
        host = FakeRdpHost(make_cert("win.test"), choice)
        hosts.append(host)
        safe = await new_safe(client, admin)
        user = await make_user(f"desk-{tag()}")
        # Nobody, an administrator included, may give rights to themselves.
        owner = await make_user(f"desk-owner-{tag()}", role="admin")
        await grant(client, admin, safe, "user", (await me(client, owner))["id"], ALL_PERMS)
        await grant(client, admin, safe, "user", (await me(client, user))["id"], ["list", "use"])
        target = await client.post(
            "/targets",
            headers=owner,
            json={
                "name": f"win-{tag()}",
                "address": "127.0.0.1",
                "port": host.port,
                "platform": "windows",
                "protocol": "rdp",
            },
        )
        assert target.status_code == 201, target.text
        created = await client.post(
            "/accounts",
            headers=owner,
            json={
                "target_id": target.json()["data"]["id"],
                "safe_id": safe,
                "username": username,
                "secret": PASSWORD,
                **account,
            },
        )
        assert created.status_code == 201, created.text
        return Desk(client, owner, desk, host, created.json()["data"], user)

    yield _make
    for host in hosts:
        host.close()


async def _until(ws, opcode: str) -> list[tuple[str, ...]]:
    parser, seen = InstructionParser(), []
    async with asyncio.timeout(10):
        while not any(i[0] == opcode for i in seen):
            seen += [(i.opcode, *i.args) for i in parser.feed(await ws.recv())]
    return seen


async def _refusal(d: Desk, ticket: str) -> str:
    async with d.connect(ticket) as ws:
        return next(i for i in await _until(ws, "error") if i[0] == "error")[1]


async def test_a_desktop_opens_with_the_vaulted_password_and_is_recorded(make_desk, guacd):
    d = await make_desk()
    async with d.connect(await d.ticket()) as ws:
        assert ws.subprotocol == "guacamole"
        seen = await _until(ws, "sync")
        assert seen[0][0] == "" and uuid.UUID(seen[0][1])  # the tunnel's id comes first
        assert ("size", "0", "1024", "768") in seen
        await ws.send(encode("", "ping", 7) + encode("key", 65507, 1) + encode("mouse", 10, 20, 1))
        assert ("", "ping", "7") in await _until(ws, "")
        # Not the browser's business: refused in silence, while the session goes on.
        await ws.send(encode("clipboard", 0, "text/plain") + encode("argv", 0, "a", "password"))
        await ws.send(encode("sync", 1000))
        for _ in range(50):
            if ("sync", "1000") in guacd.received:
                break
            await asyncio.sleep(0.05)
    assert guacd.received == [("key", "65507", "1"), ("mouse", "10", "20", "1"), ("sync", "1000")]

    [asked] = guacd.connects
    assert (asked["domain"], asked["username"], asked["password"]) == ("CORP", "ops", PASSWORD)
    assert asked["security"] == "nla" and asked["ignore-cert"] == "false"
    assert asked["cert-fingerprints"] == f"sha256:{d.host.cert.fingerprint.lower()}"
    assert asked["disable-copy"] == asked["disable-paste"] == "true"
    assert not any("PORT" in k for k in asked) and PASSWORD not in str(seen)

    row = await d.session()
    assert (row["status"], row["mode"], row["protocol"]) == ("closed", "desktop", "rdp")
    rec = await d.client.get(f"/sessions/{row['id']}/recording", headers=d.admin)
    assert rec.headers["content-type"].startswith("application/x-guacamole")
    assert rec.headers["x-wardx-recording-verified"] == "true"
    assert encode("size", 0, 1024, 768) in rec.text and encode("mouse", 10, 20, 1) in rec.text
    assert "3.key" not in rec.text and PASSWORD not in rec.text

    # First use pinned the certificate, and the session's own check-out was handed back.
    target = (await d.client.get(f"/targets/{d.account['target']['id']}", headers=d.admin)).json()
    assert target["data"]["tls_cert_fingerprint"] == d.host.cert.fingerprint
    mine = await d.client.get("/checkouts", headers=d.user, params={"mine": True})
    assert [c["status"] for c in mine.json()["data"]] == ["returned"]


async def test_a_ticket_works_once_and_only_a_real_one(make_desk, guacd):
    d = await make_desk()
    ticket = await d.ticket()
    async with d.connect(ticket) as ws:
        await _until(ws, "sync")
    for bad in (ticket, ticket[:-1] + "x", "nonsense", f"{uuid.uuid4()}.abc", ""):
        assert "expired" in await _refusal(d, bad)
    assert len(guacd.connects) == 1


async def test_an_old_ticket_or_one_from_elsewhere_is_refused(make_desk, guacd):
    d = await make_desk()
    for change in (
        "UPDATE access.desktop_tickets SET expires_at = now() - interval '1 second'",
        "UPDATE access.desktop_tickets SET source_ip = '10.9.9.9'",
    ):
        ticket = await d.ticket()
        async with session_factory()() as s:
            await s.execute(text(change))
            await s.commit()
        assert "expired" in await _refusal(d, ticket)
    assert guacd.connects == []


async def test_who_may_ask_for_a_desktop(make_desk, make_user, client, admin):
    d = await make_desk()
    url = f"/accounts/{d.account['id']}/desktop"
    assert (await client.post(url)).status_code == 401
    stranger = await make_user(f"desk-{tag()}")
    assert (await client.post(url, headers=stranger)).status_code == 404
    looker = await make_user(f"desk-{tag()}")
    key = (await me(client, looker))["id"]
    await grant(client, admin, d.account["safe"]["id"], "user", key, ["list"])
    assert (await client.post(url, headers=looker)).status_code == 403
    ssh = await new_account(client, d.admin, d.account["safe"]["id"])
    refused = await client.post(f"/accounts/{ssh['id']}/desktop", headers=d.user)
    assert refused.status_code == 409


async def test_rights_lost_after_the_ticket_count(make_desk, guacd):
    d = await make_desk()
    ticket = await d.ticket()
    async with session_factory()() as s:
        await s.execute(
            text("DELETE FROM inventory.safe_members WHERE safe_id = :s AND principal_key = :p"),
            {"s": d.account["safe"]["id"], "p": (await me(d.client, d.user))["id"]},
        )
        await s.commit()
    assert "not found" in (await _refusal(d, ticket)).lower()
    assert guacd.connects == []


async def test_another_certificate_ends_it_before_the_password_leaves(make_desk, guacd):
    d = await make_desk()
    async with d.connect(await d.ticket()) as ws:
        await _until(ws, "sync")
    await d.session()
    pinned, d.host.cert = d.host.cert.fingerprint, make_cert("win.test")
    assert "another certificate" in await _refusal(d, await d.ticket())
    assert len(guacd.connects) == 1
    assert (await d.session())["status"] == "failed"

    url = f"/targets/{d.account['target']['id']}"
    target = (await d.client.get(url, headers=d.admin)).json()["data"]
    assert target["tls_cert_fingerprint"] == pinned
    assert target["tls_cert_mismatch_fingerprint"] == d.host.cert.fingerprint
    # An administrator compares and accepts it; then it works again.
    accepted = await d.client.post(
        f"{url}/tls-cert/accept", headers=d.admin, json={"fingerprint": d.host.cert.fingerprint}
    )
    assert accepted.status_code == 200, accepted.text
    async with d.connect(await d.ticket()) as ws:
        await _until(ws, "sync")


async def test_a_host_without_tls_is_refused(make_desk, guacd):
    d = await make_desk(OLD)
    assert "old RDP encryption" in await _refusal(d, await d.ticket())
    assert guacd.connects == []


async def test_tls_without_network_level_login(make_desk, guacd):
    d = await make_desk(TLS, username="ali")
    async with d.connect(await d.ticket()) as ws:
        await _until(ws, "sync")
    assert (guacd.connects[0]["security"], guacd.connects[0]["domain"]) == ("tls", "")


async def test_a_refused_login_is_shown_and_recorded_as_failed(make_desk, guacd):
    d = await make_desk()
    guacd.after_ready, guacd.hang_up = encode("error", "Invalid login.", 769), True
    assert await _refusal(d, await d.ticket()) == "Invalid login."
    row = await d.session()
    assert (row["status"], row["close_reason"]) == ("failed", "Invalid login.")


async def test_a_browser_that_fell_silent_is_no_failure(make_desk, guacd):
    d = await make_desk()
    guacd.after_ready, guacd.hang_up = encode("error", "Aborted. See logs.", 776), True
    await _refusal(d, await d.ticket())
    row = await d.session()
    assert (row["status"], row["close_reason"]) == (
        "closed",
        "The user's browser stopped answering",
    )


async def test_a_replay_lasts_as_long_as_the_session(make_desk):
    d = await make_desk()
    async with d.connect(await d.ticket()) as ws:
        await _until(ws, "sync")
        await asyncio.sleep(1.2)  # nothing changes on the screen
    row = await d.session()
    rec = await d.client.get(f"/sessions/{row['id']}/recording", headers=d.admin)
    assert rec.headers["x-wardx-recording-verified"] == "true"
    last = [i for i in InstructionParser().feed(rec.text) if i.opcode == "sync"][-1]
    assert 1100 <= int(last.args[0]) - 1000 < 6000  # a coarse clock may round down


async def test_a_guacd_that_ignores_the_certificate_pin_is_not_used(make_desk, guacd):
    d = await make_desk()
    guacd.args = tuple(a for a in guacd.args if a != "cert-fingerprints")
    assert "cert-fingerprints" in await _refusal(d, await d.ticket())
    assert guacd.connects == []


async def test_an_administrator_ends_a_live_desktop(make_desk):
    d = await make_desk()
    async with d.connect(await d.ticket()) as ws:
        seen = await _until(ws, "sync")
        resp = await d.client.post(f"/sessions/{seen[0][1]}/terminate", headers=d.admin)
        assert resp.status_code == 200, resp.text
        last = (await _until(ws, "error"))[-1]
    assert last[1] == "Terminated by an administrator"
    assert (await d.session())["status"] == "terminated"


async def test_the_recording_limit_ends_the_session(make_desk, desk, monkeypatch):
    d = await make_desk()
    monkeypatch.setattr(desk.desktop._settings, "desktop_recording_max_mb", 0)
    assert "size limit" in await _refusal(d, await d.ticket())


async def test_remote_desktop_switched_off(make_desk, monkeypatch):
    d = await make_desk()
    monkeypatch.setattr(get_settings(), "guacd_host", "")
    resp = await d.client.post(f"/accounts/{d.account['id']}/desktop", headers=d.user)
    assert resp.status_code == 409
    info = await d.client.get("/gateway/info", headers=d.user)
    assert info.json()["data"]["desktop"] is False


@needs_ssh
async def test_a_desktop_in_a_site_opens_through_its_engine(make_desk, guacd, tmp_path):
    d = await make_desk()
    site = await SiteLab(d.client, d.admin, d.node, tmp_path).create()
    await site.move(d.account["target"]["id"])
    try:
        assert "no engine" in await _refusal(d, await d.ticket())
        await site.dial()
        await site.online()
        async with d.connect(await d.ticket()) as ws:
            await _until(ws, "sync")
            asked = guacd.connects[-1]
            assert int(asked["port"]) != d.host.port
            # What guacd was told leads to the host.
            found = await rdp_tls.probe(asked["hostname"], int(asked["port"]), 5)
            assert found.fingerprint == d.host.cert.fingerprint
    finally:
        await site.hang_up()
