"""New keys from AWS, Google Cloud and Entra ID, against stand-ins (fake_keys.py). None of this
proves that the real clouds answer the same."""

from __future__ import annotations

import json

import pytest

from src.core.config import get_settings
from src.rotation.drivers.azure import AzureAppDriver
from src.rotation.drivers.base import Credential, DriverContext, TargetRef, Transcript
from src.services.rotation import rotation_issued
from src.transport import cloud_http
from tests.integration.rotation.fake_keys import APP, BOSS, PERSON, ROBOT, FakeKeys
from tests.integration.rotation.rotation_support import CrashAt, one, tag
from tests.integration.rotation.tls_lab import TlsLab

pytestmark = pytest.mark.asyncio(loop_scope="session")

WHERE = {"aws": "amazonaws.com", "gcp": "googleapis.com", "azure": "contoso.example"}


class CloudLab(TlsLab):
    async def cloud(self, platform: str) -> dict:
        resp = await self.client.post(
            "/targets",
            headers=self.admin,
            json={
                "name": f"{platform}-{tag()}",
                "address": WHERE[platform],
                "platform": platform,
                "protocol": "api",
                "rotation_allowed": True,
            },
        )
        assert resp.status_code == 201, resp.text
        assert resp.json()["data"]["non_rotatable_reason"] is None
        return resp.json()["data"]

    async def key(self, box: dict, username: str, secret: str) -> dict:
        self.secrets.add(secret)
        return await self.login(box, username, secret)

    async def name(self, account: dict) -> str:
        found = await one("SELECT username FROM inventory.accounts WHERE id = :i", i=account["id"])
        return found["username"]


@pytest.fixture
def lab(client, admin):
    settings = get_settings()
    settings.rotation_enabled = True
    yield CloudLab(client, admin)
    settings.rotation_enabled = False


@pytest.fixture
def cloud(monkeypatch):
    fake = FakeKeys()
    monkeypatch.setattr(cloud_http, "_where", fake.where)
    monkeypatch.setattr(rotation_issued, "SETTLE_SECONDS", 0)
    yield fake
    fake.server.shutdown()


# ── AWS ──


async def test_an_aws_key_gets_a_new_id_and_the_old_one_goes(lab, cloud, client, admin):
    first = cloud.add_aws("ali")
    account = await lab.key(await lab.cloud("aws"), *first)
    cloud.slow = 5
    job = await lab.go(account)
    assert job["status"] == "succeeded", job
    ((ident, (user, secret)),) = cloud.aws_keys.items()
    assert ident != first[0] and user == "ali"
    assert (await lab.name(account), await lab.current(account["id"])) == (ident, secret)
    view = await client.get(f"/accounts/{account['id']}/rotation", headers=admin)
    data = view.json()["data"]
    assert data["made_by_provider"] and data["effective_policy"] is None
    assert data["sync_status"] == "in_sync"
    assert (await lab.go(account, "verify"))["status"] == "succeeded"
    assert (await lab.go(account))["status"] == "succeeded" and len(cloud.aws_keys) == 1


async def test_a_second_aws_key_is_never_deleted(lab, cloud):
    first, other = cloud.add_aws("ali"), cloud.add_aws("ali")
    account = await lab.key(await lab.cloud("aws"), *first)
    job = await lab.go(account)
    assert job["status"] == "failed" and other[0] in job["detail"]
    assert set(cloud.aws_keys) == {first[0], other[0]}
    assert await lab.name(account) == first[0]


async def test_a_new_key_that_never_works_is_taken_back(lab, cloud):
    first = cloud.add_aws("ali")
    account = await lab.key(await lab.cloud("aws"), *first)
    cloud.slow = 10_000
    job = await lab.go(account)
    assert job["status"] == "failed" and "removed again" in job["detail"], job
    assert set(cloud.aws_keys) == {first[0]}
    assert await lab.name(account) == first[0]
    assert await lab.current(account["id"]) == first[1]


@pytest.mark.parametrize("where", ["change_sent", "device_answered", "device_changed", "persisted"])
async def test_pamx_stops_in_the_middle(lab, cloud, where):
    first = cloud.add_aws("ali")
    account = await lab.key(await lab.cloud("aws"), *first)
    job = await lab.run((await lab.request(account["id"]))["id"], CrashAt(where))
    if where == "device_answered":
        # Made, but not stored: the current one still works, and a person sees both.
        assert job["status"] == "failed" and "already has two keys" in job["detail"], job
        assert await lab.name(account) == first[0] and first[0] in cloud.aws_keys
        return
    assert job["status"] == "succeeded", job
    assert list(cloud.aws_keys) == [await lab.name(account)] != [first[0]]


async def test_a_lost_aws_key_through_a_reconcile_account(lab, cloud):
    lost = cloud.add_aws("ali")
    account = await lab.key(await lab.cloud("aws"), lost[0], "not-the-secret")
    assert (await lab.go(account))["status"] == "failed"
    await lab.helped_by(account, *cloud.add_aws("boss"))
    assert (await lab.go(account, "reconcile"))["status"] == "succeeded"
    name = await lab.name(account)
    assert lost[0] not in cloud.aws_keys and cloud.aws_keys[name][0] == "ali"


async def test_an_aws_key_without_the_rights(lab, cloud):
    first = cloud.add_aws("ali")
    account = await lab.key(await lab.cloud("aws"), *first)
    cloud.denied = {"CreateAccessKey"}
    job = await lab.go(account)
    assert job["status"] == "failed" and "CreateAccessKey: AccessDenied" in job["detail"]
    cloud.denied = {"DeleteAccessKey"}
    job = await lab.go(account)
    assert job["status"] == "needs_attention" and "could not be removed" in job["detail"]
    resolved = await lab.client.post(
        f"/rotation/jobs/{job['id']}/resolve",
        headers=lab.admin,
        json={"action": "use_candidate", "note": "deleted the old one by hand"},
    )
    assert resolved.status_code == 200, resolved.text
    assert await lab.name(account) != first[0]
    assert cloud.aws_keys[await lab.name(account)][1] == await lab.current(account["id"])


# ── Google Cloud ──


async def test_a_google_key_file(lab, cloud):
    first = cloud.add_google()
    account = await lab.key(await lab.cloud("gcp"), ROBOT, first)
    job = await lab.go(account)
    assert job["status"] == "succeeded", job
    now = json.loads(await lab.current(account["id"]))
    assert list(cloud.google) == [now["private_key_id"]]
    assert now["private_key_id"] != json.loads(first)["private_key_id"]
    cloud.denied = {"POST"}
    job = await lab.go(account)
    assert job["status"] == "failed" and "Permission denied" in job["detail"]


@pytest.mark.parametrize("how", ["lost answer", "crash"])
async def test_a_google_key_nobody_has_is_reported(lab, cloud, how):
    account = await lab.key(await lab.cloud("gcp"), ROBOT, cloud.add_google())
    cloud.broken = {"POST"} if how == "lost answer" else set()
    crash = CrashAt("device_answered") if how == "crash" else None
    job = await lab.run((await lab.request(account["id"]))["id"], crash)
    assert job["status"] == "failed" and "current key still works" in job["detail"], job
    assert cloud.asked.count("POST") == 1, "it does not make key after key"
    assert "rotation.unknown_key" in await lab.alerts(account["id"])


# ── Entra ID ──


async def test_the_secret_of_an_application(lab, cloud):
    old, theirs = cloud.add_entra(APP), cloud.add_entra(APP, "of someone else")
    account = await lab.key(await lab.cloud("azure"), APP, old)
    cloud.slow = 4
    job = await lab.go(account)
    assert job["status"] == "succeeded", job
    now = await lab.current(account["id"])
    assert [s["is"] for s in cloud.apps[APP]] == [theirs, now]
    # An answer that got lost leaves a secret behind; the next attempt removes it by its name.
    cloud.broken = {"POST addPassword"}
    job_id = (await lab.request(account["id"]))["id"]
    await lab.tick()
    assert len(cloud.apps[APP]) == 3
    cloud.broken = set()
    assert (await lab.run(job_id))["status"] == "succeeded"
    assert [s["is"] for s in cloud.apps[APP]] == [theirs, await lab.current(account["id"])]


async def test_an_application_through_another_one(lab, cloud):
    account = await lab.key(await lab.cloud("azure"), APP, "never-was")
    await lab.helped_by(account, BOSS, cloud.add_entra(BOSS))
    assert (await lab.go(account, "reconcile"))["status"] == "succeeded"
    assert [s["is"] for s in cloud.apps[APP]] == [await lab.current(account["id"])]


async def test_the_password_of_a_person(lab, cloud, client, admin):
    cloud.people[PERSON] = "Start-Passw0rd-1x"  # gitleaks:allow
    account = await lab.login(await lab.cloud("azure"), PERSON)
    job = await lab.go(account)
    assert job["status"] == "failed" and "reconcile account" in job["detail"]
    await lab.helped_by(account, BOSS, cloud.add_entra(BOSS))
    assert (await lab.go(account))["status"] == "succeeded"
    assert cloud.people[PERSON] == await lab.current(account["id"]) != "Start-Passw0rd-1x"
    view = await client.get(f"/accounts/{account['id']}/rotation", headers=admin)
    assert view.json()["data"]["effective_policy"]["min_length"] == 14
    # A second factor is asked for only after a right password.
    cloud.signs_in = 50076
    assert (await lab.go(account, "verify"))["status"] == "succeeded"
    cloud.people[PERSON] = "Changed-Elsewhere-5"  # gitleaks:allow
    await lab.go(account, "verify")
    assert (await lab.state(account["id"]))["sync_status"] == "out_of_sync"
    cloud.denied = {f"PATCH {PERSON}"}
    job = await lab.go(account, "reconcile")
    assert job["status"] == "failed" and "User Administrator" in job["detail"]


async def test_who_is_in_a_tenant(cloud):
    target = TargetRef("t", "az", "contoso.example", 443, "azure", "api", None)
    ctx = DriverContext(Transcript([]), command_timeout=5)
    driver = AzureAppDriver()
    session = await driver.connect(target, Credential(BOSS, cloud.add_entra(BOSS)), ctx)
    found = {f.username: f.privileged for f in await driver.list_accounts(session, ctx)}
    assert found == {"ali@contoso.example": True, PERSON: False, APP: False, BOSS: True}
