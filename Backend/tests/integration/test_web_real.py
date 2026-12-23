"""Web sessions through the real browser service and a real guacd (CI; skipped without them).

WARDX_TEST_GUACD=host:port and WARDX_TEST_BROWSER=host:port; both see the browser's screens
under the browser's host name. WARDX_TEST_WEB_HOST is how the browser reaches this machine.
"""

from __future__ import annotations

import asyncio
import os

import pytest
import websockets
from sqlalchemy import text

from src.core.config import get_settings
from src.core.db import session_factory
from src.gateway.guac import InstructionParser, encode
from src.gateway.server import Gateway
from tests.integration.fake_site import FakeSite
from tests.integration.safes_support import ALL_PERMS, grant, me, new_safe, tag
from tests.tls_support import make_cert

GUACD = os.environ.get("WARDX_TEST_GUACD", "")
BROWSER = os.environ.get("WARDX_TEST_BROWSER", "")
SITE_HOST = os.environ.get("WARDX_TEST_WEB_HOST", "")
PASSWORD = "Web-Secret-9 \u00fc'\""  # gitleaks:allow
USER = "ops"

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.skipif(not (GUACD and BROWSER), reason="needs a real guacd and browser service"),
]


@pytest.fixture(scope="module")
async def node(gateway):
    host, port = BROWSER.split(":")
    guacd_host, guacd_port = GUACD.split(":")
    update = {
        "guacd_host": guacd_host,
        "guacd_port": int(guacd_port),
        "browser_host": host,
        "browser_port": int(port),
    }
    settings = get_settings()
    before = {k: getattr(settings, k) for k in update}
    for key, value in update.items():
        setattr(settings, key, value)
    node = Gateway(
        gateway.settings.model_copy(update={**update, "gateway_node": "web-gw", "desktop_port": 0})
    )
    await node.start()
    yield node
    await node.stop()
    for key, value in before.items():
        setattr(settings, key, value)


@pytest.fixture
def site():
    found = FakeSite(make_cert("site.test"), USER, PASSWORD)
    yield found
    found.close()


@pytest.fixture
async def make_account(client, admin, make_user, site):
    async def _make(path: str = "/", secret: str = PASSWORD, **login) -> tuple[dict, dict, dict]:
        safe = await new_safe(client, admin)
        user, owner = await make_user(f"web-{tag()}"), await make_user(f"web-{tag()}", role="admin")
        await grant(client, admin, safe, "user", (await me(client, owner))["id"], ALL_PERMS)
        await grant(client, admin, safe, "user", (await me(client, user))["id"], ["list", "use"])
        target = await client.post(
            "/targets",
            headers=owner,
            json={
                "name": f"site-{tag()}",
                "address": SITE_HOST,
                "port": site.port,
                "platform": "generic",
                "protocol": "https",
                "web_login": {"path": path, **login},
            },
        )
        assert target.status_code == 201, target.text
        created = await client.post(
            "/accounts",
            headers=owner,
            json={
                "target_id": target.json()["data"]["id"],
                "safe_id": safe,
                "username": USER,
                "secret": secret,
            },
        )
        assert created.status_code == 201, created.text
        return created.json()["data"], user, owner

    return _make


class Shown:
    def __init__(self) -> None:
        self.seen: list[tuple[str, ...]] = []

    def __contains__(self, opcode: str) -> bool:
        return any(i[0] == opcode for i in self.seen)

    @property
    def error(self) -> str:
        return next((i[1] for i in self.seen if i[0] == "error"), "")


async def _watch(client, node, account, user, *, seconds: float = 40, meanwhile=None) -> Shown:
    """What the user's browser gets until the site is drawn, or until the session ends when
    something is done ``meanwhile``."""
    ticket = await client.post(f"/accounts/{account['id']}/desktop", headers=user)
    assert ticket.status_code == 200, ticket.text
    url = f"ws://127.0.0.1:{node.desktop.port}/api/v1/sessions/desktop?ticket="
    shown, parser, todo = Shown(), InstructionParser(), meanwhile
    async with websockets.connect(
        url + ticket.json()["data"]["ticket"] + "&width=1000&height=600&dpi=96",
        subprotocols=["guacamole"],
        max_size=None,
    ) as ws:
        async with asyncio.timeout(seconds):
            async for message in ws:
                got = [(i.opcode, *i.args) for i in parser.feed(message)]
                shown.seen += got
                for i in got:
                    if i[0] == "sync":
                        await ws.send(encode("sync", i[1]))
                if "error" in shown or ("blob" in shown and "sync" in shown and not meanwhile):
                    break
                if todo and "sync" in shown:
                    await todo(ws)
                    todo = None
    return shown


async def _row(account: dict) -> dict:
    query = "SELECT * FROM access.sessions WHERE account_id = :a ORDER BY started_at DESC LIMIT 1"
    for _ in range(80):
        async with session_factory()() as s:
            row = (await s.execute(text(query), {"a": account["id"]})).mappings().one()
        if row["status"] != "active":
            return dict(row)
        await asyncio.sleep(0.1)
    raise AssertionError("session did not end")


async def _audited(session_id) -> list[str]:
    async with session_factory()() as s:
        rows = await s.scalars(
            text(
                "SELECT outcome FROM audit.events WHERE action = 'session.web_sign_in' "
                "AND object_id = :i"
            ),
            {"i": str(session_id)},
        )
        return list(rows)


@pytest.mark.parametrize(
    ("path", "way"),
    [("/", "/login"), ("/steps", "/steps"), ("/basic", "basic"), ("/script", "/api")],
)
async def test_a_site_opens_signed_in(client, node, site, make_account, path, way):
    account, user, admin = await make_account(path)
    shown = await _watch(client, node, account, user)
    assert shown.error == "" and "blob" in shown
    assert site.signed_in == [way] and site.refused == []
    row = await _row(account)
    assert (row["status"], row["mode"], row["protocol"]) == ("closed", "web", "https")
    assert await _audited(row["id"]) == ["success"]
    rec = await client.get(f"/sessions/{row['id']}/recording", headers=admin)
    assert rec.headers["content-type"].startswith("application/x-guacamole")
    assert rec.headers["x-wardx-recording-verified"] == "true"
    # A certificate no authority vouches for was pinned on first use.
    target = await client.get(f"/targets/{account['target']['id']}", headers=admin)
    assert target.json()["data"]["tls_cert_fingerprint"]


async def test_a_password_the_site_refuses_is_noted_and_not_left_in_the_form(
    client, node, site, make_account
):
    account, user, _ = await make_account(secret="not-the-password")  # noqa: S106
    shown = await _watch(client, node, account, user)
    assert shown.error == "" and site.signed_in == []
    assert await _audited((await _row(account))["id"]) == ["failure"]


async def test_fields_can_be_named(client, node, site, make_account):
    account, user, _ = await make_account(
        username_field="input[name=username]",
        password_field="input[name=password]",  # noqa: S106 - a CSS selector
        submit_button="button",
    )
    await _watch(client, node, account, user)
    assert site.signed_in == ["/login"]


async def test_another_certificate_ends_it_before_the_password_leaves(
    client, node, site, make_account
):
    account, user, admin = await make_account()
    async with session_factory()() as s:
        await s.execute(
            text(
                "UPDATE inventory.targets SET tls_cert_fingerprint = :f, tls_cert_pem = 'x' "
                "WHERE id = :i"
            ),
            {"f": ":".join(["AB"] * 32), "i": account["target"]["id"]},
        )
        await s.commit()
    shown = await _watch(client, node, account, user)
    assert "another certificate" in shown.error
    assert site.seen == [] and (await _row(account))["status"] == "failed"
    # The administrator compares and accepts the new one; then it opens.
    base = f"/targets/{account['target']['id']}/tls-cert"
    probe = await client.post(f"{base}/probe", headers=admin)
    assert probe.status_code == 200, probe.text
    accepted = await client.post(
        f"{base}/accept",
        headers=admin,
        json={"fingerprint": probe.json()["data"]["presented_fingerprint"]},
    )
    assert accepted.status_code == 200, accepted.text
    assert (await _watch(client, node, account, user)).error == ""


async def test_closing_the_browser_from_inside_ends_the_session(client, node, make_account):
    account, user, _ = await make_account()

    async def close_tab(ws) -> None:
        for key, down in ((65507, 1), (119, 1), (119, 0), (65507, 0)):  # Ctrl+W
            await ws.send(encode("key", key, down))

    shown = await _watch(client, node, account, user, meanwhile=close_tab)
    assert shown.error == "The browser was closed"
    assert (await _row(account))["status"] == "closed"


async def test_a_kill_ends_it(client, node, make_account):
    account, user, admin = await make_account()

    async def kill(_ws) -> None:
        async with session_factory()() as s:
            found = await s.scalar(
                text("SELECT id FROM access.sessions WHERE account_id = :a"), {"a": account["id"]}
            )
        resp = await client.post(
            f"/sessions/{found}/terminate", headers=admin, json={"reason": "test"}
        )
        assert resp.status_code == 200, resp.text

    await _watch(client, node, account, user, meanwhile=kill)
    assert (await _row(account))["status"] == "terminated"
