"""Custom roles: what holders can open, and that nobody gains more than they were given."""

from __future__ import annotations

from src.core.permission_catalog import CATALOG, GRANTABLE
from src.core.permissions import (
    ADMIN_ONLY,
    ALL_PERMISSIONS,
    APP_ONLY,
    DIRECT_GRANT_ONLY,
    PROFILE_SELF,
)
from tests.integration.safes_support import me, tag


async def _role(client, admin, *permissions: str, **extra) -> dict:
    resp = await client.post(
        "/roles",
        headers=admin,
        json={"name": f"role {tag()}", "permissions": list(permissions), **extra},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


async def _give(client, admin, headers, role_id: str):
    user_id = (await me(client, headers))["id"]
    return await client.patch(f"/users/{user_id}", headers=admin, json={"custom_role_id": role_id})


async def _holder(client, admin, make_user, *permissions: str, **extra):
    """A person holding a new role; signed in again, as a role change signs them out."""
    from tests.conftest import login

    role = await _role(client, admin, *permissions, **extra)
    name = f"holder-{tag()}"
    headers = await make_user(name)
    assert (await _give(client, admin, headers, role["id"])).status_code == 200
    return await login(client, name, "User-Passw0rd-" + name), role


def test_the_catalog_covers_every_permission_a_role_may_hold():
    assert GRANTABLE == ALL_PERMISSIONS - ADMIN_ONLY - DIRECT_GRANT_ONLY - APP_ONLY - {PROFILE_SELF}
    assert all(set(info.requires) <= GRANTABLE for info in CATALOG)


async def test_a_role_opens_its_modules_and_no_others(client, admin, make_user):
    headers, role = await _holder(client, admin, make_user, "audit.view")
    assert role["permissions"] == ["audit.view", "profile.self"]
    mine = await me(client, headers)
    assert mine["permissions"] == ["audit.view", "profile.self"]
    assert mine["custom_role_name"] == role["name"] and mine["role"] == "user"
    assert (await client.get("/audit/events", headers=headers)).status_code == 200
    # Not even what the built-in 'user' role has.
    for path in ("/dashboard/summary", "/accounts", "/safes/tree", "/checkouts", "/users"):
        assert (await client.get(path, headers=headers)).status_code == 403, path


async def test_seeing_everyone_does_not_allow_using_accounts(client, admin, make_user, lab):
    headers, _ = await _holder(client, admin, make_user, "access.view_all", "sessions.view_all")
    for path in ("/checkouts", "/requests", "/sessions"):
        assert (await client.get(path, headers=headers)).status_code == 200, path
    resp = await client.post(
        "/checkouts", headers=headers, json={"account_id": lab["account"]["id"], "reason": "x"}
    )
    assert resp.status_code == 403


async def test_needed_permissions_are_added(client, admin):
    role = await _role(client, admin, "sessions.terminate", "inventory.manage")
    assert {"sessions.view_all", "inventory.view"} <= set(role["permissions"])


async def test_editing_a_role_applies_at_once(client, admin, make_user):
    headers, role = await _holder(client, admin, make_user, "audit.view")
    assert (await client.get("/accounts", headers=headers)).status_code == 403
    resp = await client.patch(
        f"/roles/{role['id']}", headers=admin, json={"permissions": ["inventory.view"]}
    )
    assert resp.status_code == 200 and resp.json()["data"]["user_count"] == 1
    assert (await client.get("/accounts", headers=headers)).status_code == 200
    assert (await client.get("/audit/events", headers=headers)).status_code == 403
    event = (
        await client.get("/audit/events", headers=admin, params={"action": "role.update"})
    ).json()["data"][0]
    assert event["details"]["added"] == ["inventory.view"]
    assert event["details"]["removed"] == ["audit.view"]


async def test_admin_only_and_unknown_permissions_are_refused(client, admin):
    for name in ("roles.manage", "directory.manage", "access.emergency", "provider.fetch", "x.y"):
        resp = await client.post(
            "/roles", headers=admin, json={"name": f"r {tag()}", "permissions": [name]}
        )
        assert resp.status_code == 422, name


async def test_names_are_unique_and_not_built_in(client, admin):
    role = await _role(client, admin, "audit.view")
    for name in (role["name"].upper(), "Admin", "administrator"):
        resp = await client.post(
            "/roles", headers=admin, json={"name": name, "permissions": ["audit.view"]}
        )
        assert resp.status_code == 409, name


async def test_a_held_role_cannot_be_deleted(client, admin, make_user):
    headers, role = await _holder(client, admin, make_user, "audit.view")
    assert (await client.delete(f"/roles/{role['id']}", headers=admin)).status_code == 409
    user_id = (await me(client, headers))["id"]
    resp = await client.patch(f"/users/{user_id}", headers=admin, json={"role": "approver"})
    assert resp.json()["data"]["custom_role_id"] is None
    assert (await client.delete(f"/roles/{role['id']}", headers=admin)).status_code == 200


async def test_people_manager_cannot_become_or_take_over_an_admin(client, admin, make_user):
    headers, role = await _holder(client, admin, make_user, "users.manage")
    admin_id, own_id = (await me(client, admin))["id"], (await me(client, headers))["id"]
    wide = await _role(client, admin, "audit.view")
    refused = [
        client.patch(f"/users/{own_id}", headers=headers, json={"role": "admin"}),
        client.patch(f"/users/{own_id}", headers=headers, json={"custom_role_id": wide["id"]}),
        client.patch(f"/users/{admin_id}", headers=headers, json={"is_active": False}),
        client.post(
            f"/users/{admin_id}/reset-password",
            headers=headers,
            json={"new_password": "Taken-0ver-Passw0rd"},
        ),
        client.post(f"/users/{admin_id}/mfa/reset", headers=headers),
        client.put(f"/users/{own_id}/permissions/access.emergency", headers=headers),
        client.post(
            "/users",
            headers=headers,
            json={"username": f"n-{tag()}", "password": "Str0ng-Passw0rd", "role": "admin"},
        ),
        client.post("/roles", headers=headers, json={"name": "x1", "permissions": ["audit.view"]}),
        client.patch(f"/roles/{role['id']}", headers=headers, json={"requires_mfa": False}),
    ]
    for call in refused:
        resp = await call
        assert resp.status_code == 403, resp.text
    # Within their own permissions they can work.
    resp = await client.post(
        "/users",
        headers=headers,
        json={
            "username": f"n-{tag()}",
            "password": "Str0ng-Passw0rd",
            "custom_role_id": role["id"],
        },
    )
    assert resp.status_code == 201, resp.text


async def test_a_role_can_require_mfa(client, admin, make_user):
    headers, _ = await _holder(client, admin, make_user, "audit.view", requires_mfa=True)
    resp = await client.get("/audit/events", headers=headers)
    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "mfa_enrollment_required"
    assert (await client.get("/auth/mfa", headers=headers)).json()["data"]["required"] is True


async def test_the_gateway_honours_the_role(client, admin, make_user, app):
    import pytest

    from src.core.config import get_settings
    from src.gateway.broker import Broker, GatewayDenied

    role = await _role(client, admin, "audit.view")
    name = f"holder-{tag()}"
    headers = await make_user(name)
    await _give(client, admin, headers, role["id"])
    broker = Broker(get_settings(), "test")
    actor = await broker.authenticate(name, "User-Passw0rd-" + name, "10.0.0.9")
    with pytest.raises(GatewayDenied, match="role does not allow"):
        await broker.open(
            actor, target_name="any", account_username=None, mode="shell", command=None
        )
