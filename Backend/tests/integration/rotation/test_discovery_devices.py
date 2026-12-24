"""Discovery on network devices, and with the list a written password changer describes."""

from __future__ import annotations

import pytest

from src.core.enums import Platform
from src.rotation.drivers import network_users
from tests.integration.rotation.fake_cisco import FakeCisco
from tests.integration.rotation.fake_huawei import FakeHuawei
from tests.integration.rotation.fake_vendors import (
    FakeComware,
    FakeFortios,
    FakeJunos,
    FakeNxos,
    FakePanos,
)
from tests.integration.rotation.network_lab import ADMIN, ENABLE, START, USER
from tests.integration.rotation.rotation_support import tag
from tests.integration.rotation.test_changers import SCRIPT, FakeAppliance
from tests.integration.rotation.test_discovery import Console, console  # noqa: F401

USERS = {USER: START, "pamxadmin": ADMIN, "viewer": "Viewer-Passw0rd-7"}  # gitleaks:allow


async def _scan(netlab, console: Console, account: dict) -> tuple[dict, dict]:  # noqa: F811
    source = await console.source(account_id=account["id"])
    return await console.scan(source), await console.found(source)


@pytest.mark.parametrize(
    ("device", "setup"),
    [
        (FakeCisco, {}),
        (FakeNxos, {}),
        (FakeJunos, {}),
        (FakeFortios, {}),
        (FakeFortios, {"vdoms": True}),
        (FakePanos, {}),
        (FakeHuawei, {}),
        (FakeComware, {}),
    ],
)
async def test_a_devices_users_are_found(netlab, console, device, setup):  # noqa: F811
    await netlab.boot(device, users=dict(USERS), **setup)
    result, found = await _scan(netlab, console, await netlab.login())
    assert result["last_ok"], result
    seen = {n: f["privileged"] for n, f in found.items() if n != "root"}
    assert seen == {USER: True, "pamxadmin": True, "viewer": False}
    assert ("root" in found) == (device is FakeJunos)
    assert found[USER]["status"] == "imported" and found["viewer"]["status"] == "new"


async def test_cisco_needs_and_uses_the_enable_password(netlab, console, client, admin):  # noqa: F811
    await netlab.boot(FakeCisco, users=dict(USERS), privilege=1, enable=ENABLE)
    account = await netlab.login()
    result, _ = await _scan(netlab, console, account)
    assert not result["last_ok"] and "enable password" in result["last_detail"]
    templates = (await client.get("/templates", headers=admin)).json()["data"]
    device = next(t for t in templates if any(f["key"] == "enable_password" for f in t["fields"]))
    resp = await client.put(
        f"/accounts/{account['id']}/fields",
        headers=admin,
        json={"template_id": device["id"], "fields": {"enable_password": ENABLE}},
    )
    assert resp.status_code == 200, resp.text
    result, found = await _scan(netlab, console, account)
    assert result["last_ok"] and "viewer" in found, result["last_detail"]


async def test_a_login_that_may_not_look_says_so(netlab, console):  # noqa: F811
    await netlab.boot(FakeNxos, users=dict(USERS), admin=False)
    result, found = await _scan(netlab, console, await netlab.login())
    assert not result["last_ok"] and "may not list the accounts" in result["last_detail"]
    assert not found


async def test_a_written_changer_lists_accounts(netlab, console, client, admin):  # noqa: F811
    await netlab.boot(FakeAppliance, users=dict(USERS))
    account = await netlab.login()

    async def use(script: dict) -> None:
        asked = {"name": f"Lister {tag()}", "script": script}
        made = await client.post("/password-changers", headers=admin, json=asked)
        assert made.status_code == 201, made.text
        resp = await client.patch(
            f"/targets/{netlab.box['id']}",
            headers=admin,
            json={"changer_id": made.json()["data"]["id"]},
        )
        assert resp.status_code == 200, resp.text

    await use(SCRIPT)
    refused = await client.post(
        "/discovery/sources",
        headers=admin,
        json={"name": "none", "kind": "accounts", "account_id": account["id"]},
    )
    assert refused.status_code == 422 and "does not say how to list" in refused.text
    listing = {"send": "list", "line": "user={username} {any}", "admin": "admin"}
    await use({**SCRIPT, "accounts": listing})
    result, found = await _scan(netlab, console, account)
    assert result["last_ok"], result
    assert {n: f["privileged"] for n, f in found.items()} == {
        USER: False,
        "pamxadmin": True,
        "viewer": True,
    }


def test_network_only_users_are_left_out():
    text = (
        " local-user admin password irreversible-cipher x\n local-user admin service-type ssh\n"
        " local-user admin level 3\n local-user phone service-type 8021x\n"
        " local-user old password cipher x\n"
    )
    assert network_users._LISTINGS[Platform.HUAWEI_VRP].parse(text) == {"admin": True, "old": False}


def test_one_panos_user_and_nested_names():
    text = "admin {\n  permissions {\n    role-based {\n      superuser yes;\n    }\n  }\n}\n"
    assert network_users._LISTINGS[Platform.PALOALTO_PANOS].parse(text) == {"admin": True}
