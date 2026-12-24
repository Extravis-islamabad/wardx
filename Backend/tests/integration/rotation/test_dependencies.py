"""Dependencies: what runs as an account gets its new password after a change.

The Windows computer is simulated (test_windows.py runs the script on a real one); the domain
controller too.
"""

from __future__ import annotations

import asyncssh
import pytest

from src.core.config import get_settings
from src.dependencies.rotation import build_dependency_worker
from tests.integration.rotation.fake_ad import FakeAd
from tests.integration.rotation.network_lab import ADMIN, START, USER
from tests.integration.rotation.rotation_support import sql
from tests.integration.rotation.test_active_directory import AdLab
from tests.integration.rotation.test_windows import FakeWindows
from tests.integration.safes_support import grant, me, tag

pytestmark = pytest.mark.asyncio(loop_scope="session")
BOSS = "Dep-Passw0rd-11"  # gitleaks:allow
BACKUP = {"kind": "service", "name": "Backup"}
NIGHTLY = {"kind": "task", "name": "\\Jobs\\Nightly"}


async def tick() -> int:
    return await build_dependency_worker(get_settings()).run_due()


async def listed(lab, account) -> dict[str, dict]:
    resp = await lab.client.get(f"/accounts/{account['id']}/dependencies", headers=lab.admin)
    assert resp.status_code == 200, resp.text
    return {d["name"]: d for d in resp.json()["data"]}


async def register(lab, account, via, *uses, target=None, headers=None, op="", **extra):
    body = {"target_id": target or via["target"]["id"], "via_account_id": via["id"], **extra}
    if uses:
        body["uses"] = list(uses)
    url = f"/accounts/{account['id']}/dependencies{op}"
    return await lab.client.post(url, headers=headers or lab.admin, json=body)


async def past_wait(account) -> None:
    await sql(
        "UPDATE access.account_dependencies SET not_before = NOW() - INTERVAL '1 second' "
        "WHERE account_id = :i",
        i=account["id"],
    )


async def test_registered_uses_no_longer_block_and_get_the_new_password(netlab):
    box = await netlab.boot(FakeWindows, uses=[BACKUP, NIGHTLY])
    account, via = await netlab.login(), await netlab.login("pamxadmin", ADMIN)
    found = await register(netlab, account, via, op="/find")
    assert found.status_code == 200 and found.json()["data"]["found"] == [BACKUP, NIGHTLY]

    added = await register(netlab, account, via, BACKUP)
    assert added.status_code == 201, added.text
    job = await netlab.rotate(account)  # the task is not registered: still refused
    assert job["status"] == "failed" and "Nightly" in job["detail"], job
    assert "Backup" not in job["detail"] and not box.given

    assert (await register(netlab, account, via, BACKUP, NIGHTLY)).status_code == 201
    assert len(await listed(netlab, account)) == 2
    assert await tick() == 0  # they have the current password
    job = await netlab.rotate(account)
    assert job["status"] == "succeeded", job
    new = await netlab.current(account["id"])
    assert {d["status"] for d in (await listed(netlab, account)).values()} == {"waiting"}
    assert await tick() == 2
    assert box.given == {"Backup": new, "\\Jobs\\Nightly": new} and new != START
    now = await listed(netlab, account)
    assert {d["status"] for d in now.values()} == {"up_to_date"}, now
    assert await tick() == 0
    trail = await sql(
        "SELECT action, details::text AS d FROM audit.events WHERE object_id = :a "
        "AND action LIKE 'dependency.%'",
        a=account["id"],
    )
    assert [t["action"] for t in trail].count("dependency.updated") == 2
    assert not [t for t in trail if new in t["d"] or ADMIN in t["d"]]


async def test_a_service_that_stays_down_is_started_again_then_reported(netlab):
    box = await netlab.boot(FakeWindows, uses=[BACKUP])
    account, via = await netlab.login(), await netlab.login("pamxadmin", ADMIN)
    await register(netlab, account, via, BACKUP)
    await netlab.rotate(account)
    new = await netlab.current(account["id"])
    box.down = 3
    for attempt in range(1, 4):
        assert await tick() == 1 and await tick() == 0  # then it waits
        dep = (await listed(netlab, account))["Backup"]
        assert "did not start" in dep["detail"] and new not in dep["detail"], dep
        assert dep["status"] == ("failed" if attempt == 3 else "waiting")
        assert box.asked[-1]["start"] is (attempt > 1)
        await past_wait(account)
    assert await tick() == 0  # it gave up
    alerts = "SELECT acknowledged_at FROM security.alerts WHERE object_id = :i"
    assert [a["acknowledged_at"] for a in await sql(alerts, i=dep["id"])] == [None]

    url = f"/accounts/{account['id']}/dependencies/{dep['id']}"
    again = await netlab.client.post(f"{url}/update", headers=netlab.admin)
    assert again.status_code == 202, again.text
    assert await tick() == 1
    assert (await listed(netlab, account))["Backup"]["status"] == "up_to_date"
    assert (await sql(alerts, i=dep["id"]))[0]["acknowledged_at"] is not None

    quiet = await netlab.client.patch(url, headers=netlab.admin, json={"restart": False})
    assert quiet.json()["data"][0]["restart"] is False
    assert (await netlab.client.delete(url, headers=netlab.admin)).status_code == 200
    assert await listed(netlab, account) == {}


async def test_only_a_proven_password_is_passed_on(netlab):
    box = await netlab.boot(FakeWindows, uses=[BACKUP])
    account, via = await netlab.login(), await netlab.login("pamxadmin", ADMIN)
    await register(netlab, account, via, BACKUP)
    typo = "Typed-By-Hand-9q"  # gitleaks:allow
    await netlab.client.put(
        f"/accounts/{account['id']}/secret", headers=netlab.admin, json={"value": typo}
    )
    assert await tick() == 0 and not box.given
    dep = (await listed(netlab, account))["Backup"]
    url = f"/accounts/{account['id']}/dependencies/{dep['id']}/update"
    asked = await netlab.client.post(url, headers=netlab.admin)
    assert asked.status_code == 409 and "Verify" in asked.text, asked.text
    box.users[USER] = typo  # it was right after all
    await netlab.rotate(account, "verify")
    assert await tick() == 1 and box.given == {"Backup": typo}


async def test_another_host_key_gets_no_password(netlab):
    box = await netlab.boot(FakeWindows, uses=[BACKUP])
    account, via = await netlab.login(), await netlab.login("pamxadmin", ADMIN)
    await register(netlab, account, via, BACKUP)
    await netlab.rotate(account)
    other = asyncssh.generate_private_key("ssh-rsa").export_public_key().decode()
    await sql(
        "UPDATE inventory.targets SET ssh_host_key = :k WHERE id = :i", k=other, i=netlab.box["id"]
    )
    assert await tick() == 1 and not box.given
    row = await sql(
        "SELECT host_key_mismatch_at FROM inventory.targets WHERE id = :i", i=netlab.box["id"]
    )
    assert row[0]["host_key_mismatch_at"] is not None


async def test_a_domain_account_is_updated_on_other_computers(netlab):
    """Also: who may send its password to another computer."""
    box = await netlab.boot(FakeWindows, uses=[BACKUP])
    via = await netlab.login("pamxadmin", ADMIN)
    domain = AdLab(netlab.client, netlab.admin)
    try:
        safe = await netlab.safe()
        account = await domain.account(
            password=START, target=await domain.boot(), username="svc-backup",
            safe_id=safe, on_device=False,
        )  # fmt: skip
        assert isinstance(domain.dc, FakeAd)
        helper = await netlab.client.post(
            "/users", headers=netlab.admin,
            json={"username": f"dep{tag()}", "password": BOSS, "role": "admin"},
        )  # fmt: skip
        name = helper.json()["data"]["username"]
        login = await netlab.client.post(
            "/auth/login",
            json={"username": name, "password": "Dep-Passw0rd-11"},  # gitleaks:allow
        )
        boss = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
        blind = await netlab.client.post(
            "/safes", headers=netlab.admin, json={"name": f"blind-{tag()}"}
        )
        blind_id = blind.json()["data"]["id"]
        await grant(
            netlab.client, netlab.admin, blind_id, "user",
            (await me(netlab.client, boss))["id"], ["list", "manage_accounts"],
        )  # fmt: skip
        await sql(
            "UPDATE inventory.accounts SET safe_id = :s WHERE id = :i", s=blind_id, i=account["id"]
        )
        # May manage the password but not see it: may not send it elsewhere either.
        refused = await register(netlab, account, via, BACKUP, headers=boss)
        assert refused.status_code == 403, refused.text
        await sql(
            "UPDATE inventory.accounts SET safe_id = :s WHERE id = :i", s=safe, i=account["id"]
        )
        added = await register(netlab, account, via, BACKUP)
        assert added.status_code == 201, added.text
        await domain.go(account)
        assert await tick() == 1
        assert box.given == {"Backup": await domain.current(account["id"])}
        assert box.asked[-1]["domain"] == "corp.example"
    finally:
        domain.dc.stop()


async def test_what_cannot_be_registered(netlab):
    await netlab.boot(FakeWindows)
    account, via = await netlab.login(), await netlab.login("pamxadmin", ADMIN)
    first = netlab.box
    other_box = netlab.router
    await netlab.boot(FakeWindows)
    elsewhere = await netlab.login("pamxadmin", ADMIN)
    await other_box.stop()
    moved = await register(netlab, account, elsewhere, BACKUP)
    assert moved.status_code == 409 and "own computer" in moved.text, moved.text
    wrong = await register(netlab, account, elsewhere, BACKUP, target=first["id"])
    assert wrong.status_code == 409 and "on that computer" in wrong.text, wrong.text
    bad = await register(netlab, account, via, {"kind": "cron", "name": "x"})
    assert bad.status_code == 422
    down = await register(netlab, account, via, op="/find")
    assert down.status_code == 409 and "Could not connect" in down.text, down.text
