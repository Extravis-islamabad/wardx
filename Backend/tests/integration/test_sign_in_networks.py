"""Where people may sign in from: the console, live sessions, refreshes and the gateway."""

from __future__ import annotations

import pytest

from src.cli.main import run
from src.core.config import get_settings
from tests.conftest import login
from tests.integration.safes_support import me, tag

HERE = "127.0.0.1"


@pytest.fixture
async def network(client, admin):
    """Adds networks, and removes them after the test."""
    added: list[str] = []

    async def _add(expect: int = 201, **values):
        body = {"name": f"net {tag()}", "cidrs": ["10.9.0.0/16"], **values}
        resp = await client.post("/sign-in-networks", headers=admin, json=body)
        assert resp.status_code == expect, resp.text
        if expect == 201:
            added.append(resp.json()["data"]["id"])
        return resp.json()

    yield _add
    for network_id in added:
        await client.delete(f"/sign-in-networks/{network_id}", headers=admin)


async def _person(client, make_user):
    name = f"net-{tag()}"
    headers = await make_user(name)
    return name, "User-Passw0rd-" + name, headers, (await me(client, headers))["id"]


async def _sign_in(client, name: str, password: str):
    return await client.post("/auth/login", json={"username": name, "password": password})


async def test_a_covered_person_is_kept_out_at_once_and_let_back_in(
    client, admin, make_user, network
):
    name, password, headers, user_id = await _person(client, make_user)
    tokens = (await _sign_in(client, name, password)).json()["data"]
    saved = (await network(users=[user_id], cidrs=["10.9.1.7", "10.9.1.7/32"]))["data"]
    assert saved["cidrs"] == ["10.9.1.7/32"]
    assert saved["users"] == [{"id": user_id, "username": name}]

    # The session they already have, its refresh, and a new sign-in.
    assert (await client.get("/auth/me", headers=headers)).status_code == 401
    refresh = {"refresh_token": tokens["refresh_token"]}
    assert (await client.post("/auth/refresh", json=refresh)).status_code == 401
    refused = await _sign_in(client, name, password)
    wrong = await _sign_in(client, name, "Not-The-Passw0rd-1")
    assert refused.status_code == 401 and refused.json()["error"] == wrong.json()["error"]
    events = await client.get(f"/audit/events?search={name}", headers=admin)
    assert "address_not_allowed" in events.text

    # A second network that includes this address opens it again.
    await network(users=[user_id], cidrs=[f"{HERE}/8"])
    assert (await client.get("/auth/me", headers=headers)).status_code == 200
    assert (await _sign_in(client, name, password)).status_code == 200


async def test_an_address_forwarded_by_the_proxy_counts(client, admin, make_user, network):
    _, _, headers, user_id = await _person(client, make_user)
    await network(users=[user_id])
    settings = get_settings()
    before, settings.trusted_proxies = settings.trusted_proxies, [HERE]
    try:
        for address, status in (("10.9.3.4", 200), ("10.10.3.4", 401), ("10.9.3.4, 8.8.8.8", 401)):
            seen = {**headers, "X-Forwarded-For": address}
            assert (await client.get("/auth/me", headers=seen)).status_code == status, address
    finally:
        settings.trusted_proxies = before
    # Without a trusted proxy the header is only a claim.
    seen = {**headers, "X-Forwarded-For": "10.9.3.4"}
    assert (await client.get("/auth/me", headers=seen)).status_code == 401


async def test_roles_cover_their_holders_only(client, admin, make_user, network):
    _, _, plain, plain_id = await _person(client, make_user)
    auditor = await make_user(f"net-aud-{tag()}", "auditor")
    role = await client.post(
        "/roles", headers=admin, json={"name": f"r {tag()}", "permissions": ["audit.view"]}
    )
    role_id = role.json()["data"]["id"]
    name, password, _, holder_id = await _person(client, make_user)
    await client.patch(f"/users/{holder_id}", headers=admin, json={"custom_role_id": role_id})
    holder = await login(client, name, password)

    async def reached() -> list[int]:
        return [
            (await client.get("/auth/me", headers=h)).status_code for h in (plain, auditor, holder)
        ]

    # A custom role's holder counts as that role, not as the built-in 'user' beneath it.
    await network(roles=["auditor"])
    assert await reached() == [200, 401, 200]
    await network(custom_roles=[role_id])
    assert await reached() == [200, 401, 401]


async def test_nobody_shuts_themselves_out(client, admin, network):
    my_id = (await me(client, admin))["id"]
    listing = (await client.get("/sign-in-networks", headers=admin)).json()["data"]
    assert listing["your_address"] == HERE
    for people in ({"roles": ["admin"]}, {"users": [my_id]}):
        refused = await network(expect=409, **people)
        assert HERE in refused["error"]["message"]
    mine = (await network(roles=["admin"], cidrs=[HERE]))["data"]
    body = {"name": mine["name"], "cidrs": ["10.9.0.0/16"], "roles": ["admin"]}
    url = f"/sign-in-networks/{mine['id']}"
    assert (await client.put(url, headers=admin, json=body)).status_code == 409
    # Nothing of the refused changes was kept.
    after = (await client.get("/sign-in-networks", headers=admin)).json()["data"]["networks"]
    assert [n["cidrs"] for n in after] == [[f"{HERE}/32"]]


async def test_bad_input_is_refused(client, admin, make_user, network):
    await network(expect=422, roles=["user"], cidrs=["10.9.0.0/99"])
    await network(expect=422, roles=["user"], cidrs=["office"])
    await network(expect=422)  # for nobody
    await network(expect=422, users=["00000000-0000-0000-0000-000000000001"])
    first = (await network(roles=["user"], cidrs=[HERE]))["data"]
    await network(expect=409, roles=["user"], cidrs=[HERE], name=first["name"].upper())
    _, _, headers, _ = await _person(client, make_user)
    assert (await client.get("/sign-in-networks", headers=headers)).status_code == 403


async def test_the_command_line_is_the_way_back_in(client, make_user, network):
    _, _, headers, user_id = await _person(client, make_user)
    await network(users=[user_id])
    assert (await client.get("/auth/me", headers=headers)).status_code == 401
    said: list[str] = []
    assert await run(["networks", "clear"], init=False, out=said.append) == 0
    assert "Removed 1" in said[0]
    assert (await client.get("/auth/me", headers=headers)).status_code == 200


async def test_the_gateway_applies_them_too(client, admin, make_user, network, gateway):
    import asyncssh

    name, password, _, user_id = await _person(client, make_user)

    async def signs_in() -> bool:
        try:
            conn = await asyncssh.connect(
                HERE,
                gateway.port,
                username=f"{name}%x%y",
                password=password,
                known_hosts=None,
                client_keys=None,
                agent_path=None,
                config=None,
                preferred_auth="password",
            )
        except (asyncssh.PermissionDenied, asyncssh.DisconnectError):
            return False
        conn.close()
        return True

    assert await signs_in()
    await network(users=[user_id])
    assert not await signs_in()
