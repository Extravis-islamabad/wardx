"""Event rules: matching, telling people, web calls and password changes."""

from __future__ import annotations

import asyncio
import json
import ssl
from datetime import timedelta

import pytest

from src.dependencies.event_rules import run_event_rules
from src.models import utcnow
from src.transport import webhook
from tests.integration.rotation.rotation_support import one, sql, tag
from tests.integration.safes_support import checkout, me
from tests.tls_support import make_cert, server_context


class Rules:
    def __init__(self, client, headers) -> None:
        self.client = client
        self.headers = headers

    async def call(self, method: str, path: str = "", expect: int = 200, headers=None, **kw):
        resp = await self.client.request(
            method, f"/event-rules{path}", headers=headers or self.headers, **kw
        )
        assert resp.status_code == expect, resp.text
        return resp.json().get("data")

    async def add(self, expect: int = 201, **body) -> dict:
        body = {"name": f"rule-{tag()}", "actions": ["checkout.create"], **body}
        rule = await self.call("POST", "", expect, json=body)
        # Adding it is on the trail as well; start from here.
        await run_event_rules()
        return rule

    async def get(self, rule: dict) -> dict:
        return next(r for r in await self.call("GET") if r["id"] == rule["id"])


@pytest.fixture
async def rules(client, admin):
    await run_event_rules()
    yield Rules(client, admin)
    await sql("DELETE FROM notify.event_rules")


@pytest.fixture
async def receiver(monkeypatch):
    """A web server on this machine that notes what it is sent and answers ``codes``."""
    cert = make_cert("127.0.0.1")
    got: list[tuple[str, dict]] = []
    codes: list[int] = []

    async def serve(reader, writer):
        head = (await reader.readuntil(b"\r\n\r\n")).decode()
        size = next(int(x[15:]) for x in head.split("\r\n") if x.startswith("Content-Length:"))
        got.append((head.split("\r\n")[0], json.loads(await reader.readexactly(size))))
        code = codes.pop(0) if codes else 204
        writer.write(f"HTTP/1.1 {code} X\r\nLocation: https://elsewhere.example\r\n\r\n".encode())
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0, ssl=server_context(cert))

    def trusting() -> ssl.SSLContext:
        context = ssl.create_default_context(cadata=cert.cert_pem)
        context.check_hostname = False
        return context

    monkeypatch.setattr(webhook, "refused", lambda _: False)
    monkeypatch.setattr(webhook, "_context", trusting)
    server.url = f"https://127.0.0.1:{server.sockets[0].getsockname()[1]}/hook?token=t0ken-7"
    server.got, server.codes = got, codes
    yield server
    server.close()


async def test_people_are_told_once_and_only_about_what_the_rule_names(
    rules, rotlab, client, admin, make_user
):
    auditor = await make_user(f"auditor-{tag()}", "auditor")
    who = [(await me(client, auditor))["id"]]
    top = await rotlab.safe()
    below = await rotlab.safe()
    await sql("UPDATE inventory.safes SET parent_id = :p WHERE id = :i", p=top, i=below)
    inside, outside = await rotlab.account(safe_id=below), await rotlab.account()
    rule = await rules.add(recipients=who, safe_id=top)
    await rules.add(recipients=who, outcome="failure")
    await rules.add(recipients=who, enabled=False)

    for account in (inside, outside):
        assert (await checkout(client, admin, account["id"])).status_code == 201
    assert await run_event_rules() == 1
    assert await run_event_rules() == 0
    mine = (await client.get("/notifications", headers=auditor)).json()["data"]
    assert [n["title"] for n in mine] == [rule["name"]]
    assert "admin: checkout.create" in mine[0]["body"] and inside["username"] in mine[0]["body"]
    assert (await rules.get(rule))["match_count"] == 1


async def test_opening_pages_only_counts_when_asked_for(rules, client, admin, make_user):
    who = [(await me(client, await make_user(f"auditor-{tag()}", "auditor")))["id"]]
    everything = await rules.add(recipients=who, actions=["*"])
    views = await rules.add(recipients=who, actions=["targets.view"])
    before = (await rules.get(everything))["match_count"]
    await client.get("/targets", headers=admin)
    await run_event_rules()
    assert (await rules.get(everything))["match_count"] == before
    assert (await rules.get(views))["match_count"] >= 1


async def test_who_may_keep_rules_and_what_is_refused(rules, client, make_user):
    auditor = await make_user(f"auditor-{tag()}", "auditor")
    user = await make_user(f"user-{tag()}")
    await rules.call("GET", expect=403, headers=auditor)
    who = [(await me(client, user))["id"]]
    await rules.add(422)
    await rules.add(422, recipients=who)
    await rules.add(422, change_password=True, actions=["DROP TABLE"])
    for url in (
        "http://example.com/x",
        "https://user:pw@example.com/",
        "https://exa mple.com/",
        "https://example.com/\r\nHost: x",
    ):
        await rules.add(422, webhook_url=url)


async def test_a_web_call_is_retried_and_its_address_never_shown(
    rules, rotlab, client, admin, receiver
):
    rule = await rules.add(webhook_url=receiver.url)
    assert rule["webhook_host"] == "127.0.0.1"
    account = await rotlab.account()
    receiver.codes[:] = [500]
    assert (await checkout(client, admin, account["id"])).status_code == 201
    await run_event_rules()
    assert (await rules.get(rule))["last_problem"] == "127.0.0.1 answered 500"
    await run_event_rules()
    assert len(receiver.got) == 1  # not due yet

    await sql("UPDATE notify.event_tasks SET next_at = :at", at=utcnow() - timedelta(seconds=1))
    await run_event_rules()
    assert (await rules.get(rule))["last_problem"] is None
    line, body = receiver.got[1]
    assert line == "POST /hook?token=t0ken-7 HTTP/1.1"
    assert body["events"][0]["action"] == "checkout.create" and body["text"].startswith("PAMX: ")
    assert await sql("SELECT 1 FROM notify.event_tasks") == []

    # Saved again without an address, the old one stays; "" takes it off.
    same = {"name": rule["name"], "actions": rule["actions"], "change_password": True}
    assert (await rules.call("PUT", f"/{rule['id']}", json=same))["webhook_host"]
    assert (await rules.call("POST", f"/{rule['id']}/test"))["ok"] is True
    assert receiver.got[-1][1]["test"] is True
    receiver.codes[:] = [302]
    assert "answered 302" in (await rules.call("POST", f"/{rule['id']}/test"))["problem"]
    await rules.call("PUT", f"/{rule['id']}", json={**same, "webhook_url": ""})
    await rules.call("POST", f"/{rule['id']}/test", 422)

    trail = await sql("SELECT details::text AS d FROM audit.events WHERE action LIKE 'event_rule%'")
    assert trail and not any("t0ken-7" in row["d"] for row in trail)
    kept = "SELECT 1 FROM vault.secrets WHERE owner_type = 'event_webhook'"
    assert await sql(kept) == []


async def test_giving_up_is_noted_and_sets_off_nothing(rules, rotlab, client, admin, receiver):
    rule = await rules.add(webhook_url=receiver.url, actions=["*"])
    assert (await checkout(client, admin, (await rotlab.account())["id"])).status_code == 201
    receiver.codes[:] = [503] * 5
    await run_event_rules()
    past = utcnow() - timedelta(seconds=1)
    await sql("UPDATE notify.event_tasks SET next_at = :at, attempts = 6", at=past)
    await run_event_rules()
    assert await sql("SELECT 1 FROM notify.event_tasks") == []
    failed = await one("SELECT * FROM audit.events WHERE action = 'event_rule.task_failed'")
    assert failed["details"]["name"] == rule["name"]
    calls = len(receiver.got)
    await run_event_rules()
    assert len(receiver.got) == calls


async def test_a_password_change_uses_the_rights_of_whoever_saved_the_rule(
    rules, rotlab, client, admin
):
    rule = await rules.add(change_password=True)
    account = await rotlab.account()
    assert (await checkout(client, admin, account["id"])).status_code == 201
    await run_event_rules()
    job = await one("SELECT * FROM access.rotation_jobs WHERE account_id = :a", a=account["id"])
    assert rule["name"] in job["note"] and (await rules.get(rule))["last_problem"] is None

    other = await rotlab.account(safe_id=await rotlab.safe())
    await sql("DELETE FROM inventory.safe_members WHERE safe_id = :s", s=other["safe"]["id"])
    await sql(
        "INSERT INTO inventory.safe_members (safe_id, principal_type, principal_key, permissions)"
        " VALUES (:s, 'role', 'admin', ARRAY['list','use','retrieve'])",
        s=other["safe"]["id"],
    )
    assert (await checkout(client, admin, other["id"])).status_code == 201
    await run_event_rules()
    assert (await rules.get(rule))["last_problem"]
    none = "SELECT 1 FROM access.rotation_jobs WHERE account_id = :a"
    assert await sql(none, a=other["id"]) == []


async def test_a_rule_rests_when_its_owner_may_no_longer_keep_rules(rules, client, make_user):
    boss = await make_user(f"boss-{tag()}", "admin")
    who = (await me(client, boss))["id"]
    rule = await Rules(client, boss).add(recipients=[who], actions=["target.create"])
    await sql("UPDATE iam.users SET is_active = FALSE WHERE id = :i", i=who)
    body = {"name": f"t-{tag()}", "address": "10.0.0.9", "platform": "linux", "protocol": "ssh"}
    await client.post("/targets", headers=rules.headers, json=body)
    await run_event_rules()
    assert "save it again" in (await rules.get(rule))["last_problem"]


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "::1", "169.254.169.254", "0.0.0.0", "::ffff:127.0.0.1"],  # noqa: S104
)
def test_a_web_call_never_reaches_this_machine(address):
    assert webhook.refused(address)


async def test_a_certificate_nobody_vouches_for_is_refused(receiver, monkeypatch):
    monkeypatch.setattr(webhook, "_context", ssl.create_default_context)
    with pytest.raises(webhook.WebhookError, match="not trusted"):
        await webhook.post(receiver.url, b"{}")
