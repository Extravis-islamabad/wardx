"""Files kept with an account: who adds, sees and reads them, and that they are sealed."""

from __future__ import annotations

import hashlib

import pytest
from sqlalchemy import text

from src.core.db import session_factory
from src.services.inventory import account_file_service
from tests.integration.safes_support import (
    ALL_PERMS,
    checkout,
    grant,
    me,
    new_account,
    new_safe,
    tag,
)
from tests.integration.test_break_glass import REASON, make_holder
from tests.integration.test_personal_folders import entry

CONTENT = b"-----BEGIN MADE UP-----\x00\xff\r\nkept as it is\n"


@pytest.fixture
async def owner(make_user) -> dict:
    return await make_user(f"keeper{tag()}", role="admin")


@pytest.fixture
async def account(client, admin, owner) -> dict:
    safe_id = await new_safe(client, admin)
    await grant(client, admin, safe_id, "user", (await me(client, owner))["id"], ALL_PERMS)
    return {**await new_account(client, owner, safe_id), "safe_id": safe_id}


async def add(client, headers, account_id, name="server.pem", content=CONTENT):
    return await client.post(
        f"/accounts/{account_id}/files", headers=headers, params={"name": name}, content=content
    )


async def names(client, headers, account_id) -> list[str]:
    resp = await client.get(f"/accounts/{account_id}/files", headers=headers)
    assert resp.status_code == 200, resp.text
    return [f["name"] for f in resp.json()["data"]]


async def sealed(file_id: str) -> int:
    async with session_factory()() as s:
        rows = await s.execute(
            text("SELECT ciphertext FROM vault.secrets WHERE owner_id = :i"), {"i": file_id}
        )
        found = [bytes(r[0]) for r in rows]
    assert not any(b"MADE UP" in c for c in found)
    return len(found)


async def test_a_file_leaves_the_vault_only_with_a_check_out(client, admin, owner, account):
    made = await add(client, owner, account["id"], "C:\\keys\\Zertifikat für web.pem")
    assert made.status_code == 201, made.text
    data = made.json()["data"]
    assert data["name"] == "Zertifikat für web.pem" and data["size"] == len(CONTENT)
    assert data["sha256"] == hashlib.sha256(CONTENT).hexdigest()
    assert await sealed(data["id"]) == 1

    held = (await checkout(client, owner, account["id"])).json()["data"]
    shown = await client.post(f"/checkouts/{held['id']}/reveal", headers=owner)
    (listed,) = shown.json()["data"]["files"]
    assert listed == {"id": data["id"], "name": data["name"], "size": len(CONTENT)}
    url = f"/checkouts/{held['id']}/files/{data['id']}"
    got = await client.post(url, headers=owner)
    assert got.status_code == 200 and got.content == CONTENT
    assert got.headers["content-type"] == "application/octet-stream"
    assert got.headers["cache-control"] == "no-store"
    assert got.headers["content-disposition"].startswith(
        "attachment; filename*=UTF-8''Zertifikat%20"
    )
    # Not for someone else, not for another account's file, and not once it is returned.
    assert (await client.post(url, headers=admin)).status_code == 403
    other = await new_account(client, owner, account["safe_id"])
    theirs = (await add(client, owner, other["id"])).json()["data"]["id"]
    wrong = await client.post(f"/checkouts/{held['id']}/files/{theirs}", headers=owner)
    assert wrong.status_code == 404
    await client.post(f"/checkouts/{held['id']}/checkin", headers=owner)
    assert (await client.post(url, headers=owner)).status_code == 409
    async with session_factory()() as s:
        rows = await s.execute(
            text("SELECT details::text FROM audit.events WHERE action = 'secret.file_read'")
        )
        assert any(data["id"] in r[0] and "MADE UP" not in r[0] for r in rows)


async def test_who_may_add_and_see_them(client, admin, owner, account, make_user):
    viewer, stranger = await make_user(f"viewer{tag()}"), await make_user(f"stranger{tag()}")
    file_id = (await add(client, owner, account["id"])).json()["data"]["id"]
    who = (await me(client, viewer))["id"]
    # Even manage_accounts in the folder is not enough without the right to manage accounts.
    await grant(client, admin, account["safe_id"], "user", who, ["list", "use", "manage_accounts"])
    assert await names(client, viewer, account["id"]) == ["server.pem"]
    assert (await add(client, viewer, account["id"], "x")).status_code == 403
    gone = await client.delete(f"/accounts/{account['id']}/files/{file_id}", headers=viewer)
    assert gone.status_code == 403
    assert (await checkout(client, viewer, account["id"])).status_code == 403
    assert (await add(client, stranger, account["id"], "x")).status_code == 404
    listed = await client.get(f"/accounts/{account['id']}/files", headers=stranger)
    assert listed.status_code == 404


async def test_what_is_refused(client, owner, account, monkeypatch):
    monkeypatch.setattr(account_file_service, "MAX_FILES", 1)
    for name, content in (("a", b""), ("..", b"x"), ("dir/", b"x"), ("a" * 201, b"x")):
        assert (await add(client, owner, account["id"], name, content)).status_code == 422, name
    big = b"x" * (account_file_service.MAX_BYTES + 1)
    assert (await add(client, owner, account["id"], "big", big)).status_code == 422
    assert (await add(client, owner, account["id"], "evil\u202egnp.exe")).status_code == 201
    assert await names(client, owner, account["id"]) == ["evilgnp.exe"]
    full = await add(client, owner, account["id"], "b")
    assert full.status_code == 409 and "at most" in full.json()["error"]["message"]
    monkeypatch.setattr(account_file_service, "MAX_FILES", 5)
    twice = await add(client, owner, account["id"], "EVILGNP.exe")
    assert twice.status_code == 409 and "already" in twice.json()["error"]["message"]


@pytest.mark.parametrize("how", ["file", "account", "target"])
async def test_deleting_shreds_the_content(client, owner, account, how):
    file_id = (await add(client, owner, account["id"])).json()["data"]["id"]
    url = {
        "file": f"/accounts/{account['id']}/files/{file_id}",
        "account": f"/accounts/{account['id']}",
        "target": f"/targets/{account['target']['id']}",
    }[how]
    gone = await client.delete(url, headers=owner)
    assert gone.status_code == 200, gone.text
    assert await sealed(file_id) == 0


async def test_in_a_personal_folder(client, make_user):
    user = await make_user(f"u{tag()}")
    mine = await entry(client, user)
    made = await add(client, user, mine["id"], "recovery codes.txt")
    assert made.status_code == 201, made.text
    held = (await checkout(client, user, mine["id"])).json()["data"]
    url = f"/checkouts/{held['id']}/files/{made.json()['data']['id']}"
    assert (await client.post(url, headers=user)).content == CONTENT


async def test_break_glass_reaches_them(client, admin, make_user, owner, account):
    file_id = (await add(client, owner, account["id"])).json()["data"]["id"]
    holder = (await make_holder(client, admin, make_user))["headers"]
    seen = await client.post(
        f"/accounts/{account['id']}/emergency-reveal", headers=holder, json={"reason": REASON}
    )
    data = seen.json()["data"]
    assert [f["id"] for f in data["files"]] == [file_id]
    url = f"/checkouts/{data['checkout_id']}/files/{file_id}"
    assert (await client.post(url, headers=holder)).content == CONTENT
