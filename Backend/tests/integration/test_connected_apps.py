"""Connecting an app: a code that works once, tokens that reach little, and how it ends."""

from __future__ import annotations

import base64
import hashlib
import secrets

import pytest

from src.core.app_scope import app_may
from src.core.config import get_settings
from tests.integration.safes_support import me, tag
from tests.integration.test_personal_folders import entry

HERE = f"https://{get_settings().extension_ids[0]}.chromiumapp.org/pamx"


def pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


async def agree(client, headers, challenge, kind="browser", redirect=HERE):
    body = {"kind": kind, "name": "Chrome on a test", "challenge": challenge, "redirect": redirect}
    return await client.post("/auth/apps", headers=headers, json=body)


async def connect(client, headers, **extra) -> tuple[dict, dict]:
    """(headers with the app's token, the tokens)"""
    verifier, challenge = pkce()
    agreed = await agree(client, headers, challenge, **extra)
    assert agreed.status_code == 200, agreed.text
    body = {"code": agreed.json()["data"]["code"], "verifier": verifier}
    got = await client.post("/auth/apps/token", json=body)
    assert got.status_code == 200, got.text
    # Once.
    assert (await client.post("/auth/apps/token", json=body)).status_code == 401
    tokens = got.json()["data"]
    return {"Authorization": f"Bearer {tokens['access_token']}"}, tokens


@pytest.fixture
async def user(make_user) -> dict:
    return await make_user(f"apps{tag()}")


async def test_an_app_reaches_only_what_it_needs(client, make_user):
    boss = await make_user(f"boss{tag()}", role="admin")
    app, tokens = await connect(client, boss)
    assert (await me(client, app))["id"] == (await me(client, boss))["id"]
    assert (await client.get("/accounts/for-site?host=x.example", headers=app)).status_code == 200
    for method, path in (("GET", "/users"), ("GET", "/audit/events"), ("POST", "/auth/apps")):
        refused = await client.request(method, path, headers=app, json={})
        assert refused.status_code == 403, path
        assert "This app may not" in refused.json()["error"]["message"]
    # The kind goes along with the tokens it gets later.
    again = await client.post("/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    fresh = {"Authorization": f"Bearer {again.json()['data']['access_token']}"}
    assert (await client.get("/users", headers=fresh)).status_code == 403
    [listed] = (await client.get("/auth/apps", headers=boss)).json()["data"]
    assert listed["name"] == "Chrome on a test" and listed["last_ip"]


def test_paths_are_matched_whole():
    some = "11111111-1111-1111-1111-111111111111"
    assert app_may("browser", "POST", f"/api/v1/checkouts/{some}/reveal")
    assert not app_may("browser", "POST", f"/api/v1/checkouts/{some}/reveal/more")
    assert not app_may("browser", "POST", f"/api/v1/accounts/{some}/desktop/client")
    assert app_may("desktop", "POST", f"/api/v1/accounts/{some}/desktop/client")
    assert not app_may("other", "GET", "/api/v1/users")


@pytest.mark.parametrize(
    ("kind", "redirect"),
    [
        ("browser", "https://evil.example/pamx"),
        ("browser", f"https://{'a' * 32}.chromiumapp.org/"),
        ("browser", HERE.replace(".org/", ".org.evil.example/")),
        ("browser", "http://127.0.0.1:5000/"),
        ("desktop", "http://127.0.0.1.evil.example:5000/"),
        ("desktop", "http://127.0.0.1:5000/@evil.example"),
        ("desktop", HERE),
    ],
)
async def test_only_a_known_app_gets_a_code(client, user, kind, redirect):
    refused = await agree(client, user, pkce()[1], kind, redirect)
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "unknown_app"


async def test_a_stolen_code_is_worth_nothing(client, user):
    verifier, challenge = pkce()
    code = (await agree(client, user, challenge)).json()["data"]["code"]
    stolen = {"code": code, "verifier": secrets.token_urlsafe(48)}
    assert (await client.post("/auth/apps/token", json=stolen)).status_code == 401
    # Someone tried it, so it is over for the app too.
    rightful = {"code": code, "verifier": verifier}
    assert (await client.post("/auth/apps/token", json=rightful)).status_code == 401
    assert (await client.get("/auth/apps", headers=user)).json()["data"] == []


async def test_how_it_ends(client, admin, make_user):
    name = f"ends{tag()}"
    user = await make_user(name)
    other = await make_user(f"other{tag()}")
    first, _ = await connect(client, user)
    second, tokens = await connect(
        client, user, kind="desktop", redirect="http://127.0.0.1:50123/done"
    )
    # One's own only, one by one.
    apps = (await client.get("/auth/apps", headers=user)).json()["data"]
    mine = {a["kind"]: a["id"] for a in apps}
    foreign = await client.delete(f"/auth/apps/{mine['browser']}", headers=other)
    assert foreign.status_code == 404
    assert (await client.delete("/auth/apps/current", headers=first)).status_code == 200
    assert (await client.get("/auth/me", headers=first)).status_code == 401
    # Signing out of the console leaves the other connected.
    assert (await client.post("/auth/logout", headers=user)).status_code == 200
    assert (await client.get("/auth/me", headers=user)).status_code == 401
    assert (await client.get("/auth/me", headers=second)).status_code == 200
    # A changed role ends everything.
    who = (await me(client, second))["id"]
    changed = await client.patch(f"/users/{who}", headers=admin, json={"role": "auditor"})
    assert changed.status_code == 200, changed.text
    assert (await client.get("/auth/me", headers=second)).status_code == 401
    refresh = {"refresh_token": tokens["refresh_token"]}
    assert (await client.post("/auth/refresh", json=refresh)).status_code == 401


async def test_accounts_for_a_site(client, user, make_user):
    host = f"mail-{tag()}.example.com"
    exact = await entry(client, user, address=host)
    whole = await entry(client, user, address=f"https://{host.upper()}:8443/login")
    await entry(client, user, address=f"{host}.evil.example")
    await entry(client, user, address=f"x{host}")
    app, _ = await connect(client, user)
    found = await client.get("/accounts/for-site", headers=app, params={"host": host})
    assert {a["id"] for a in found.json()["data"]} == {exact["id"], whole["id"]}
    stranger = await make_user(f"s{tag()}")
    nothing = await client.get("/accounts/for-site", headers=stranger, params={"host": host})
    assert nothing.json()["data"] == []
    wild = await client.get("/accounts/for-site", headers=app, params={"host": "%"})
    assert wild.status_code == 422
