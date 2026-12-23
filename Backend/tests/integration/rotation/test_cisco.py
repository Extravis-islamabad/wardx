"""The Cisco IOS driver end to end against a simulated router (no lab device yet, so the
driver is lab-unverified)."""

from __future__ import annotations

import pytest

from tests.integration.rotation.fake_cisco import FakeCisco
from tests.integration.rotation.network_lab import ADMIN, ENABLE, START, USER

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.parametrize("scrypt", [True, False])
async def test_a_password_is_changed_saved_and_verified(netlab, scrypt):
    router = await netlab.boot(FakeCisco, scrypt=scrypt)
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert (job["status"], job["verify_result"]) == ("succeeded", "verified"), job
    new = await netlab.current(account["id"])
    assert new != START and router.users[USER] == new
    router.reload()
    assert router.users[USER] == new  # it was saved, not only set
    assert router.users["pamxadmin"] == ADMIN
    sent = [x for x in router.typed if x.startswith("username ")]
    assert len(sent) == (1 if scrypt else 2)


async def test_a_low_privilege_login_uses_its_enable_password(netlab):
    router = await netlab.boot(FakeCisco, privilege=1, enable=ENABLE)
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert job["status"] == "failed" and "no enable password" in job["detail"], job
    assert router.users[USER] == START

    templates = (await netlab.client.get("/templates", headers=netlab.admin)).json()["data"]
    template = next(t for t in templates if t["name"] == "Network device login")

    async def store(value: str) -> None:
        resp = await netlab.client.put(
            f"/accounts/{account['id']}/fields",
            headers=netlab.admin,
            json={"template_id": template["id"], "fields": {"enable_password": value}},
        )
        assert resp.status_code == 200, resp.text

    await store("wrong-one")
    job = await netlab.rotate(account)
    assert job["status"] == "failed" and "refused the enable password" in job["detail"], job
    assert router.typed.count("wrong-one") == 1  # one try only
    assert router.users[USER] == START

    await store(ENABLE)
    job = await netlab.rotate(account)
    assert job["status"] == "succeeded", job
    assert router.users[USER] == await netlab.current(account["id"]) != START


async def test_a_lost_password_is_reset_through_another_administrator(netlab):
    router = await netlab.boot(FakeCisco)
    account = await netlab.login(password="Not-The-Device-One-9")  # gitleaks:allow
    await netlab.helped_by(account, "pamxadmin", ADMIN)
    job = await netlab.rotate(account, "reconcile")
    assert job["status"] == "succeeded", job
    assert router.users[USER] == await netlab.current(account["id"])
    assert router.users["pamxadmin"] == ADMIN


@pytest.mark.parametrize(
    ("setup", "message"),
    [
        ({"old_style": {USER}}, "stored the old way"),
        (
            {
                "config": [
                    "aaa authentication login default group tacacs+ local",
                    "line con 0",
                    "line vty 0 4",
                ]
            },
            "AAA server",
        ),
    ],
)
async def test_a_change_that_could_not_work_is_never_sent(netlab, setup, message):
    router = await netlab.boot(FakeCisco, **setup)
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert job["status"] == "failed" and message in job["detail"], job
    assert router.users[USER] == START
    assert "configure terminal" not in router.typed


async def test_local_logins_on_the_vty_lines_are_not_mistaken_for_aaa(netlab):
    await netlab.boot(
        FakeCisco,
        config=[
            "aaa authentication login default group tacacs+ local",
            "aaa authentication login SSH local",
            "line vty 0 4",
            " login authentication SSH",
        ],
    )
    job = await netlab.rotate(await netlab.login())
    assert job["status"] == "succeeded", job


async def test_a_user_the_device_does_not_have_is_not_created(netlab):
    router = await netlab.boot(FakeCisco)
    account = await netlab.login("ghost")
    await netlab.helped_by(account, "pamxadmin", ADMIN)
    job = await netlab.rotate(account, "reconcile")
    assert job["status"] == "failed" and "no local user" in job["detail"], job
    assert "ghost" not in router.users


async def test_a_refused_password_leaves_the_old_one_in_use(netlab):
    router = await netlab.boot(
        FakeCisco, faults={"username": ["% Password too short - must be at least 30 characters."]}
    )
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert job["status"] == "failed" and "refused the change" in job["detail"], job
    assert await netlab.current(account["id"]) == START == router.users[USER]


@pytest.mark.parametrize("fault", ["drop", "drop-after", "% Something PAMX does not know"])
async def test_an_unclear_answer_is_settled_by_logging_in(netlab, fault):
    router = await netlab.boot(FakeCisco, faults={"username": [fault]})
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert job["status"] == "succeeded", job
    assert router.users[USER] == await netlab.current(account["id"]) != START


async def test_a_configuration_lock_is_waited_out(netlab):
    router = await netlab.boot(
        FakeCisco, faults={"configure": ["% Configuration mode is locked by process 'x'"]}
    )
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert job["status"] == "succeeded" and job["attempts"] == 2, job
    assert (USER, False) not in router.logins[:-1]  # only the final wrong-password check
    assert router.users[USER] == await netlab.current(account["id"])


async def test_when_saving_fails_the_old_password_is_put_back(netlab):
    busy = "startup-config file open failed (Device or resource busy)"
    router = await netlab.boot(FakeCisco, faults={"copy": [busy, busy]})
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert job["status"] == "failed" and "rolled back" in job["detail"], job
    assert router.users[USER] == START == await netlab.current(account["id"])


async def test_verify_logs_in_and_changes_nothing(netlab):
    router = await netlab.boot(FakeCisco)
    account = await netlab.login()
    job = await netlab.rotate(account, "verify")
    assert (job["status"], job["verify_result"]) == ("succeeded", "verified"), job
    assert router.logins == [(USER, True), (USER, False)]
    assert router.typed == []
