"""The folder tree: inherited members, moves, and the self-grant guard on them."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text

from src.core.db import session_factory
from src.repositories.provider.credential_repository import CredentialRepository
from src.repositories.safes.approval_policy_repository import ApprovalPolicyRepository
from src.repositories.safes.safe_health_repository import SafeHealthRepository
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


async def folder(client, headers, parent_id=None, **extra) -> dict:
    resp = await client.post(
        "/safes", headers=headers, json={"name": f"f-{tag()}", "parent_id": parent_id, **extra}
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


async def move(client, headers, folder_id, parent_id, inherit):
    return await client.put(
        f"/safes/{folder_id}/location",
        headers=headers,
        json={"parent_id": parent_id, "inherit_permissions": inherit},
    )


async def second_admin(client, admin, make_user) -> tuple[dict, str]:
    """An admin who fills folders, so the first admin holds nothing inside them."""
    headers = await make_user(f"adm{tag()}", "admin")
    return headers, (await me(client, headers))["id"]


async def filled(client, admin, other, other_id, folder_id) -> dict:
    await grant(client, admin, folder_id, "user", other_id, ALL_PERMS)
    return await new_account(client, other, folder_id)


async def tree(client, headers) -> dict[str, dict]:
    rows = (await client.get("/safes/tree", headers=headers)).json()["data"]
    return {f["id"]: f for f in rows}


async def test_members_flow_down_every_level_and_stop_where_inheritance_stops(
    client, admin, make_user
):
    user = await make_user(f"u{tag()}")
    uid = (await me(client, user))["id"]
    root = await folder(client, admin)
    child = await folder(client, admin, root["id"])
    grandchild = await folder(client, admin, child["id"])
    private = await folder(client, admin, child["id"], inherit_permissions=False)
    assert child["inherit_permissions"] and not private["inherit_permissions"]

    await grant(client, admin, root["id"], "user", uid, ["list", "retrieve"])
    seen = await tree(client, user)
    assert {root["id"], child["id"], grandchild["id"]} <= set(seen)
    assert private["id"] not in seen
    assert (await client.get(f"/safes/{private['id']}", headers=user)).status_code == 404
    got = (await client.get(f"/safes/{grandchild['id']}", headers=user)).json()["data"]
    assert got["my_permissions"] == ["list", "retrieve"]
    assert got["member_count"] == 1


async def test_inherited_access_really_opens_the_secret_and_is_really_lost(
    client, admin, make_user
):
    other, other_id = await second_admin(client, admin, make_user)
    user = await make_user(f"u{tag()}")
    uid = (await me(client, user))["id"]
    root = await folder(client, admin)
    child = await folder(client, admin, root["id"])
    await grant(client, admin, root["id"], "user", other_id, ALL_PERMS)
    account = await new_account(client, other, child["id"], exclusive_checkout=False)
    assert (await checkout(client, user, account["id"])).status_code == 404
    member = await grant(client, admin, root["id"], "user", uid, ["list", "retrieve"])
    assert (await checkout(client, user, account["id"])).status_code == 201
    gone = await client.delete(f"/safes/{root['id']}/members/{member['id']}", headers=admin)
    assert gone.status_code == 200
    assert (await client.get(f"/accounts/{account['id']}", headers=user)).status_code == 404


async def test_a_hidden_parent_is_not_named(client, admin, make_user):
    user = await make_user(f"u{tag()}")
    uid = (await me(client, user))["id"]
    root = await folder(client, admin)
    child = await folder(client, admin, root["id"], inherit_permissions=False)
    await grant(client, admin, child["id"], "user", uid, ["list"])
    seen = await tree(client, user)
    assert seen[child["id"]]["parent_id"] is None
    assert root["id"] not in seen


async def test_inherited_members_change_only_on_the_parent(client, admin, make_user):
    uid = (await me(client, await make_user(f"u{tag()}")))["id"]
    root = await folder(client, admin)
    child = await folder(client, admin, root["id"])
    member = await grant(client, admin, root["id"], "user", uid, ["list"])
    base = f"/safes/{child['id']}/members"
    listed = (await client.get(base, headers=admin)).json()["data"]
    assert [m["id"] for m in listed] == [member["id"]]
    assert (await add_member(client, admin, child["id"], "user", uid, ["list"])).status_code == 409
    url = f"{base}/{member['id']}"
    body = {"permissions": ["list", "use"]}
    assert (await client.patch(url, headers=admin, json=body)).status_code == 409
    assert (await client.delete(url, headers=admin)).status_code == 409


async def test_stopping_inheritance_keeps_access_and_moves_the_branch(client, admin, make_user):
    user = await make_user(f"u{tag()}")
    uid = (await me(client, user))["id"]
    root = await folder(client, admin)
    child = await folder(client, admin, root["id"])
    grandchild = await folder(client, admin, child["id"])
    member = await grant(client, admin, root["id"], "user", uid, ["list"])
    assert (await move(client, admin, child["id"], root["id"], False)).status_code == 200
    # The copy stands alone: losing the root membership no longer matters below.
    await client.delete(f"/safes/{root['id']}/members/{member['id']}", headers=admin)
    seen = await tree(client, user)
    assert root["id"] not in seen
    assert {child["id"], grandchild["id"]} <= set(seen)


async def test_moving_a_branch_into_your_own_reach_is_a_refused_self_grant(
    client, admin, make_user
):
    other, other_id = await second_admin(client, admin, make_user)
    admin_id = (await me(client, admin))["id"]
    mine = await folder(client, admin)
    await grant(client, other, mine["id"], "user", admin_id, ALL_PERMS)
    top = await folder(client, admin)
    inner = await folder(client, admin, top["id"])
    await grant(client, admin, top["id"], "user", other_id, ALL_PERMS)
    # The account sits in a subfolder: the guard looks at the whole branch.
    account = await new_account(client, other, inner["id"])

    refused = await move(client, admin, top["id"], mine["id"], True)
    assert refused.status_code == 403
    assert refused.json()["error"]["code"] == "self_grant_forbidden"
    assert (await client.get(f"/accounts/{account['id']}", headers=admin)).status_code == 404
    async with session_factory()() as s:
        logged = await s.scalar(
            text(
                "SELECT count(*) FROM audit.events WHERE action = 'safe.move' "
                "AND outcome = 'failure' AND safe_id = :i"
            ),
            {"i": uuid.UUID(top["id"])},
        )
    assert logged == 1
    # Without inheriting, the same move gives the mover nothing, so it is allowed.
    assert (await move(client, admin, top["id"], mine["id"], False)).status_code == 200
    assert (await client.get(f"/accounts/{account['id']}", headers=admin)).status_code == 404
    # Switching inheritance on in place is the same self-grant.
    assert (await move(client, admin, top["id"], mine["id"], True)).status_code == 403


async def test_no_cycles_no_orphan_inheritance_and_sibling_names(client, admin):
    root = await folder(client, admin)
    child = await folder(client, admin, root["id"])
    assert (await move(client, admin, root["id"], child["id"], True)).status_code == 409
    assert (await move(client, admin, root["id"], root["id"], True)).status_code == 409
    assert (await move(client, admin, child["id"], None, True)).status_code == 409
    assert (await move(client, admin, child["id"], str(uuid.uuid4()), True)).status_code == 404
    name = {"name": child["name"]}
    dup = await client.post("/safes", headers=admin, json={**name, "parent_id": root["id"]})
    assert dup.status_code == 409
    same_name = await folder(client, admin, **name)
    assert (await move(client, admin, same_name["id"], root["id"], True)).status_code == 409


async def test_only_safe_managers_move_folders(client, admin, make_user):
    user = await make_user(f"u{tag()}")
    root = await folder(client, admin)
    assert (await move(client, user, root["id"], None, False)).status_code == 403


async def test_approvers_apps_and_health_follow_inheritance(client, admin, make_user):
    other, other_id = await second_admin(client, admin, make_user)
    approver_id = (await me(client, await make_user(f"a{tag()}", "approver")))["id"]
    root = await folder(client, admin)
    child = await folder(client, admin, root["id"])
    await grant(client, admin, root["id"], "user", other_id, ALL_PERMS)
    await grant(client, admin, root["id"], "user", approver_id, ["list", "approve"])
    account = await new_account(client, other, child["id"])
    created = await client.post("/apps", headers=admin, json={"name": f"app-{tag()}"})
    assert created.status_code == 201, created.text
    data = created.json()["data"]
    app_id = (data.get("app") or data)["id"]
    async with session_factory()() as s:
        found = CredentialRepository(s)
        assert await found.by_account(uuid.UUID(app_id), uuid.UUID(account["id"])) is None
    await grant(client, admin, root["id"], "app", app_id, ["fetch"])
    async with session_factory()() as s:
        found = CredentialRepository(s)
        assert await found.by_account(uuid.UUID(app_id), uuid.UUID(account["id"])) is not None
        holders = await ApprovalPolicyRepository(s).approve_holders(uuid.UUID(child["id"]))
        assert uuid.UUID(approver_id) in holders
        health = {h.safe_id: h for h in await SafeHealthRepository(s).summaries()}
    assert health[uuid.UUID(child["id"])].user_members == 2


async def test_list_by_folder_with_and_without_subfolders(client, admin, make_user):
    other, other_id = await second_admin(client, admin, make_user)
    root = await folder(client, admin)
    child = await folder(client, admin, root["id"])
    a = await filled(client, admin, other, other_id, root["id"])
    b = await new_account(client, other, child["id"])

    async def ids(**params):
        r = await client.get("/accounts", headers=other, params={"safe_id": root["id"], **params})
        return {x["id"] for x in r.json()["data"]}

    assert await ids() == {a["id"]}
    assert await ids(include_subfolders=True) == {a["id"], b["id"]}


async def test_shelves_are_personal_ordered_and_never_widen_access(client, admin, make_user):
    other, other_id = await second_admin(client, admin, make_user)
    user = await make_user(f"u{tag()}")
    uid = (await me(client, user))["id"]
    safe = await new_safe(client, admin)
    a = await filled(client, admin, other, other_id, safe)
    b = await new_account(client, other, safe)
    member = await grant(client, admin, safe, "user", uid, ["list", "retrieve"])

    async def shelf(name, headers=user):
        r = await client.get("/accounts", headers=headers, params={"shelf": name})
        assert r.status_code == 200, r.text
        return [x["id"] for x in r.json()["data"]]

    for account in (b, b, a):
        r = await client.post(f"/accounts/{account['id']}/open", headers=user)
        assert r.status_code == 200, r.text
    assert await shelf("recent") == [a["id"], b["id"]]
    assert await shelf("most_opened") == [b["id"], a["id"]]
    for _ in range(2):  # starring twice is harmless
        assert (await client.put(f"/accounts/{a['id']}/star", headers=user)).status_code == 200
    assert await shelf("starred") == [a["id"]]
    assert await shelf("starred", other) == []
    one = (await client.get(f"/accounts/{a['id']}", headers=user)).json()["data"]
    assert one["starred"] is True
    assert (await checkout(client, user, b["id"])).status_code == 201
    assert await shelf("held") == [b["id"]]
    await client.delete(f"/accounts/{a['id']}/star", headers=user)
    assert await shelf("starred") == []

    await client.delete(f"/safes/{safe}/members/{member['id']}", headers=admin)
    assert await shelf("recent") == []
    assert (await client.put(f"/accounts/{a['id']}/star", headers=user)).status_code == 404
    assert (await client.post(f"/accounts/{a['id']}/open", headers=user)).status_code == 404
