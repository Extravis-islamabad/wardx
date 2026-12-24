"""Policies that follow the folder tree."""

from __future__ import annotations

from src.models import Safe
from src.repositories.safes.policy_inheritance_repository import POLICY_COLUMNS
from tests.integration.safes_support import me, tag

APPROVAL = {
    "approval_required": True,
    "levels": [{"required_approvals": 2}, {}],
    "ticket_mode": "required",
    "ticket_pattern": r"CHG-\d{4}",
}
ROTATION = {"rotate_after_use": True, "rotation_interval_days": 30, "verify_interval_hours": 6}


async def _folder(client, admin, parent=None, **extra) -> str:
    resp = await client.post(
        "/safes", headers=admin, json={"name": f"p-{tag()}", "parent_id": parent, **extra}
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]["id"]


async def _get(client, admin, folder, what="policy") -> dict:
    data = (await client.get(f"/safes/{folder}/{what}", headers=admin)).json()["data"]
    return {k: v for k, v in data.items() if k != "safe_id"}


async def _move(client, admin, folder, parent, **extra):
    return await client.put(
        f"/safes/{folder}/location",
        headers=admin,
        json={"parent_id": parent, "inherit_permissions": False, **extra},
    )


def test_every_policy_column_is_copied():
    # A policy column added later must be inherited too, or said here not to be.
    own = {
        "id",
        "name",
        "description",
        "is_active",
        "parent_id",
        "inherit_permissions",
        "permission_source_id",
        "inherit_policy",
        "owner_id",
        "created_by",
        "created_at",
        "updated_at",
    }
    assert set(Safe.__table__.c.keys()) - own == set(POLICY_COLUMNS)


async def test_a_new_subfolder_of_an_approval_folder_needs_approval(client, admin):
    root = await _folder(client, admin)
    assert (
        await client.put(f"/safes/{root}/policy", headers=admin, json=APPROVAL)
    ).status_code == 200
    child = await _folder(client, admin, root)
    got = await _get(client, admin, child)
    assert got == await _get(client, admin, root)
    assert got["approval_required"] and len(got["levels"]) == 2


async def test_a_change_reaches_followers_and_stops_at_own_policies(client, admin):
    root = await _folder(client, admin)
    child = await _folder(client, admin, root)
    grandchild = await _folder(client, admin, child)
    own = await _folder(client, admin, root, inherit_policy=False)
    under_own = await _folder(client, admin, own)
    for path, body in (
        ("policy", APPROVAL),
        ("rotation-policy", ROTATION),
        ("app-fetch", {"allow_app_fetch": True, "app_cache_seconds": 60}),
    ):
        resp = await client.put(f"/safes/{root}/{path}", headers=admin, json=body)
        assert resp.status_code == 200, resp.text
        want = await _get(client, admin, root, path)
        assert await _get(client, admin, child, path) == want
        assert await _get(client, admin, grandchild, path) == want
        assert await _get(client, admin, own, path) != want
        assert await _get(client, admin, under_own, path) != want
    event = (
        await client.get("/audit/events", headers=admin, params={"action": "safe.policy_update"})
    ).json()["data"][0]
    assert set(event["details"]["applied_to"]) == {child, grandchild}


async def test_an_inherited_policy_is_changed_above_or_after_letting_go(client, admin):
    root = await _folder(client, admin)
    await client.put(f"/safes/{root}/policy", headers=admin, json=APPROVAL)
    child = await _folder(client, admin, root)
    for path, body in (("policy", {}), ("rotation-policy", ROTATION), ("app-fetch", {})):
        resp = await client.put(f"/safes/{child}/{path}", headers=admin, json=body)
        assert resp.status_code == 409, path
    assert (await _move(client, admin, child, root, inherit_policy=False)).status_code == 200
    # Letting go keeps the policy as it was.
    assert (await _get(client, admin, child))["approval_required"] is True
    assert (await client.put(f"/safes/{child}/policy", headers=admin, json={})).status_code == 200
    assert (await _get(client, admin, root))["approval_required"] is True


async def test_moving_takes_the_new_parents_policies_down_the_branch(client, admin):
    strict = await _folder(client, admin)
    await client.put(f"/safes/{strict}/policy", headers=admin, json=APPROVAL)
    branch = await _folder(client, admin)
    leaf = await _folder(client, admin, branch)
    # A folder with its own policies keeps them when it moves...
    assert (await _move(client, admin, branch, strict)).status_code == 200
    assert (await _get(client, admin, leaf))["approval_required"] is False
    # ...until it is told to take its parent's.
    assert (await _move(client, admin, branch, strict, inherit_policy=True)).status_code == 200
    assert (await _get(client, admin, leaf))["approval_required"] is True
    # Back at the top level it has its own again, unchanged.
    resp = await _move(client, admin, branch, None)
    assert resp.status_code == 200 and resp.json()["data"]["inherit_policy"] is False
    assert (await _get(client, admin, branch))["approval_required"] is True
    assert (await _move(client, admin, branch, None, inherit_policy=True)).status_code == 409


async def test_an_account_in_an_inheriting_folder_waits_for_approval(client, admin, make_user):
    from tests.integration.safes_support import ALL_PERMS, checkout, grant, new_account

    other = await make_user(f"pa{tag()}", "admin")
    root = await _folder(client, admin)
    await client.put(f"/safes/{root}/policy", headers=admin, json=APPROVAL)
    child = await _folder(client, admin, root)
    await grant(client, admin, root, "user", (await me(client, other))["id"], ALL_PERMS)
    account = await new_account(client, other, child)
    assert account["requires_approval"] is True
    resp = await checkout(client, other, account["id"])
    assert resp.status_code in (403, 409), resp.text
