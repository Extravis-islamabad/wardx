"""Personal folders: only their owner, and nothing in or out."""

from __future__ import annotations

import asyncio

import pytest

from tests.integration.safes_support import (
    ALL_PERMS,
    add_member,
    checkout,
    grant,
    me,
    new_account,
    new_safe,
    tag,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")
MINE = "My-Own-Passw0rd-1"  # gitleaks:allow


async def mine(client, headers) -> str:
    resp = await client.put("/personal/folder", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["id"]


async def entry(client, headers, **extra) -> dict:
    body = {"name": f"Mail {tag()}", "address": "mail.example.com", "username": "me@x", **extra}
    resp = await client.post("/personal/accounts", headers=headers, json={"secret": MINE, **body})
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


async def rows(client, headers, path: str) -> dict[str, dict]:
    data = (await client.get(path, headers=headers)).json()["data"]
    return {r["id"]: r for r in data}


async def reveal(client, headers, account_id) -> str:
    held = await checkout(client, headers, account_id)
    assert held.status_code == 201, held.text
    resp = await client.post(f"/checkouts/{held.json()['data']['id']}/reveal", headers=headers)
    assert resp.status_code == 200, resp.text
    return str(resp.json()["data"])


async def test_everyone_gets_one_folder_that_only_they_see(client, admin, make_user):
    name = f"u{tag()}"
    user, other = await make_user(name), await make_user(f"u{tag()}")
    first, second = await asyncio.gather(mine(client, user), mine(client, user))
    assert first == second == await mine(client, user) != await mine(client, other)
    account = await entry(client, user)
    assert account["personal"] and account["safe"]["id"] == first
    assert MINE in await reveal(client, user, account["id"])

    seen = await rows(client, user, "/safes/tree")
    assert seen[first]["name"] == name and seen[first]["parent_id"] is None
    assert seen[first]["personal"]
    for stranger in (other, admin):
        assert account["id"] not in await rows(client, stranger, "/accounts?page_size=100")
        assert (await client.get(f"/accounts/{account['id']}", headers=stranger)).status_code == 404
        assert (await checkout(client, stranger, account["id"])).status_code == 404
        assert account["target"]["id"] not in await rows(client, stranger, "/targets?page_size=100")
        hidden = await client.get(f"/targets/{account['target']['id']}", headers=stranger)
        assert hidden.status_code == 404
    # An administrator sees that the folder is there, below the one that holds them all.
    assert first not in await rows(client, other, "/safes/tree")
    tree = await rows(client, admin, "/safes/tree")
    assert tree[first]["parent_id"] and tree[tree[first]["parent_id"]]["personal"]
    assert tree[first]["my_permissions"] == []


async def test_an_ordinary_user_changes_and_deletes_only_their_own(client, admin, make_user):
    user, other = await make_user(f"u{tag()}"), await make_user(f"u{tag()}")
    account = await entry(client, user)
    url = f"/personal/accounts/{account['id']}"
    changed = await client.patch(
        url, headers=user, json={"name": "Bank", "username": "me2", "secret": MINE + "x"}
    )
    assert changed.status_code == 200, changed.text
    data = changed.json()["data"]
    assert (data["target"]["name"], data["username"]) == ("Bank", "me2")
    assert MINE + "x" in await reveal(client, user, account["id"])
    # Two people may use one name; one person may not use it twice.
    await entry(client, other, name="Bank")
    twice = {"name": "bank", "username": "z", "secret": MINE}
    assert (await client.post("/personal/accounts", headers=user, json=twice)).status_code == 409

    shared = await new_account(client, admin, "00000000-0000-0000-0000-000000005afe")
    await mine(client, other)
    for headers, target in ((other, account["id"]), (user, shared["id"]), (admin, account["id"])):
        path = f"/personal/accounts/{target}"
        tried = await client.patch(path, headers=headers, json={"username": "x"})
        assert tried.status_code == 404, tried.text
        assert (await client.delete(path, headers=headers)).status_code == 404
    assert (await client.delete(url, headers=user)).status_code == 409  # still checked out
    held = await rows(client, user, "/checkouts?page_size=100")
    for one in held.values():
        await client.post(f"/checkouts/{one['id']}/checkin", headers=user)
    gone = await client.delete(url, headers=user)
    assert gone.status_code == 200, gone.text
    await entry(client, user, name="Bank")  # its name is free again


async def test_nothing_and_nobody_moves_in_or_out(client, admin, make_user):
    boss = await make_user(f"adm{tag()}", "admin")
    boss_id = (await me(client, boss))["id"]
    folder = await mine(client, boss)
    personal = await entry(client, boss)
    shared_safe = await new_safe(client, admin)
    # May manage the password in it, but not see it.
    await grant(client, admin, shared_safe, "user", boss_id, ["list", "manage_accounts"])
    shared = await new_account(client, boss, shared_safe)

    moved = await client.patch(f"/accounts/{shared['id']}", headers=boss, json={"safe_id": folder})
    assert moved.status_code == 409, moved.text
    out = await client.patch(
        f"/accounts/{personal['id']}", headers=boss, json={"safe_id": shared_safe}
    )
    assert out.status_code == 409, out.text
    body = {"target_id": shared["target"]["id"], "safe_id": folder, "username": "x"}
    assert (await client.post("/accounts", headers=boss, json=body)).status_code == 409
    body = {"target_id": personal["target"]["id"], "safe_id": shared_safe, "username": "x"}
    assert (await client.post("/accounts", headers=boss, json=body)).status_code == 404

    stranger = await make_user(f"u{tag()}")
    sid = (await me(client, stranger))["id"]
    root = (await rows(client, admin, "/safes/tree"))[folder]["parent_id"]
    for safe in (folder, root):
        added = await add_member(client, admin, safe, "user", sid, ALL_PERMS)
        assert added.status_code == 409, added.text
        renamed = await client.patch(f"/safes/{safe}", headers=admin, json={"name": "x"})
        assert renamed.status_code == 409
        place = {"parent_id": shared_safe, "inherit_permissions": True}
        assert (
            await client.put(f"/safes/{safe}/location", headers=admin, json=place)
        ).status_code == 409
        inside = {"parent_id": safe, "inherit_permissions": False}
        assert (
            await client.put(f"/safes/{shared_safe}/location", headers=admin, json=inside)
        ).status_code == 409
        child = {"name": f"c{tag()}", "parent_id": safe}
        assert (await client.post("/safes", headers=admin, json=child)).status_code == 409


async def test_it_is_never_opened_or_rotated_and_can_be_switched_off(client, admin, make_user):
    boss = await make_user(f"adm{tag()}", "admin")
    account = await entry(client, boss)
    opened = await client.post(f"/accounts/{account['id']}/desktop", headers=boss)
    assert opened.status_code == 404 and "Target" in opened.text, opened.text
    rotated = await client.post(
        f"/accounts/{account['id']}/rotate", headers=boss, json={"reason": "test"}
    )
    assert rotated.status_code == 409, rotated.text
    folder = account["safe"]["id"]
    off = await client.patch(f"/safes/{folder}", headers=admin, json={"is_active": False})
    assert off.status_code == 200, off.text
    url = f"/personal/accounts/{account['id']}"
    assert (await client.patch(url, headers=boss, json={"username": "y"})).status_code == 403
    assert (await checkout(client, boss, account["id"])).status_code == 403
    health = (await client.get("/safes/health", headers=admin)).json()["data"]["safes"]
    assert folder not in {h["safe_id"] for h in health}
