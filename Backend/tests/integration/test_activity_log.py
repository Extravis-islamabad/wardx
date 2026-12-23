"""Every action leaves an audit event: views, refusals, failures and quiet changes."""

from __future__ import annotations

import csv
import io

from tests.integration.safes_support import me, tag


async def _events(client, admin, **params) -> list[dict]:
    resp = await client.get("/audit/events", headers=admin, params={"page_size": 100, **params})
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def _by(client, admin, headers, **params) -> list[dict]:
    return await _events(client, admin, actor_id=(await me(client, headers))["id"], **params)


async def test_opening_a_page_is_recorded_once_while_it_refreshes(client, admin, make_user):
    user = await make_user(f"viewer-{tag()}")
    for _ in range(3):
        assert (await client.get("/accounts", headers=user)).status_code == 200
    seen = [e for e in await _by(client, admin, user) if e["action"] == "accounts.view"]
    assert len(seen) == 1
    assert seen[0]["details"]["request"] == "GET /accounts"
    # Looking for something else is another action.
    await client.get("/accounts", headers=user, params={"search": "core"})
    seen = [e for e in await _by(client, admin, user) if e["action"] == "accounts.view"]
    assert len(seen) == 2 and seen[0]["details"]["query"] == {"search": "core"}


async def test_background_reads_are_not_actions(client, admin, make_user):
    user = await make_user(f"idle-{tag()}")
    for path in ("/auth/me", "/notifications/unread-count", "/accounts/stats", "/safes/tree"):
        assert (await client.get(path, headers=user)).status_code == 200
    assert {e["action"] for e in await _by(client, admin, user)} == {"auth.login"}


async def test_a_refused_request_is_recorded(client, admin, make_user):
    user = await make_user(f"nosy-{tag()}")
    assert (await client.get("/users", headers=user)).status_code == 403
    for _ in range(2):  # every attempted change counts
        resp = await client.post("/safes", headers=user, json={"name": "mine"})
        assert resp.status_code == 403
    denied = await _by(client, admin, user, action="access.denied")
    assert [e["details"]["request"] for e in denied] == ["POST /safes", "POST /safes", "GET /users"]
    assert {e["outcome"] for e in denied} == {"failure"}


async def test_a_failed_change_is_recorded_without_its_body(client, admin):
    resp = await client.post("/users", headers=admin, json={"username": "x", "password": "Leak-1"})
    assert resp.status_code == 422
    event = (await _events(client, admin, action="action.failed"))[0]
    assert event["details"] == {"request": "POST /users", "status": 422}


async def test_a_change_no_service_audits_is_recorded(client, admin, lab):
    account = lab["account"]["id"]
    assert (await client.put(f"/accounts/{account}/star", headers=admin)).status_code == 200
    event = (await _events(client, admin, object_id=account))[0]
    assert event["action"].startswith("accounts.") and event["object_type"] == "account"
    assert event["details"]["request"] == "PUT /accounts/{account_id}/star"
    assert event["object_name"] == "netadmin on fake-rtr"


async def test_an_audited_change_is_not_recorded_twice(client, admin):
    before = (await _events(client, admin))[0]["seq"]
    resp = await client.post("/safes", headers=admin, json={"name": f"once-{tag()}"})
    assert resp.status_code == 201
    new = [e["action"] for e in await _events(client, admin) if e["seq"] > before]
    assert [a for a in new if not a.endswith(".view")] == ["safe.create"]


async def test_the_address_is_the_persons_not_the_proxys(client, admin, make_user, monkeypatch):
    from src.core.config import get_settings

    user = await make_user(f"far-{tag()}")
    # The test client connects from 127.0.0.1, standing in for the reverse proxy.
    monkeypatch.setattr(get_settings(), "trusted_proxies", ["127.0.0.0/8"])
    forwarded = {**user, "X-Forwarded-For": "1.1.1.1, 192.168.20.5"}
    await client.get("/targets", headers=forwarded)
    monkeypatch.undo()
    await client.get("/targets", headers=forwarded, params={"search": "direct"})
    direct, proxied = await _by(client, admin, user, action="targets.view")
    assert proxied["source_ip"] == "192.168.20.5"
    assert direct["source_ip"] == "127.0.0.1"  # a header from anyone else is ignored


async def test_filters_and_export(client, admin, make_user):
    name = f"exp-{tag()}"
    user = await make_user(name)
    await client.get("/accounts", headers=user)
    await client.get("/users", headers=user)
    assert {e["outcome"] for e in await _events(client, admin, search=name, outcome="failure")} == {
        "failure"
    }
    shown = {e["action"] for e in await _events(client, admin, search=name, hide_views=True)}
    assert "accounts.view" not in shown and "access.denied" in shown

    resp = await client.get("/audit/export", headers=admin, params={"search": name})
    assert resp.status_code == 200 and resp.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(resp.text)))
    assert rows and {r["actor"] for r in rows} == {name}
    assert (await _events(client, admin, action="audit.export"))[0]["details"]["events"] == len(
        rows
    )
    assert (await client.get("/audit/export", headers=user)).status_code == 403


async def test_the_chain_still_verifies(client, admin):
    resp = await client.post("/audit/verify", headers=admin)
    assert resp.json()["data"]["ok"] is True


def test_csv_cells_cannot_become_formulas():
    from src.routers.v1.audit.audit_csv import _cell

    assert _cell("=HYPERLINK(1)") == "'=HYPERLINK(1)" and _cell("alice") == "alice"
