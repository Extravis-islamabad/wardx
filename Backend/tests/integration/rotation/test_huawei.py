"""The Huawei VRP driver end to end against a simulated switch (no lab device yet, so the
driver is lab-unverified)."""

from __future__ import annotations

import pytest

from tests.integration.rotation.fake_huawei import FakeHuawei
from tests.integration.rotation.network_lab import ADMIN, START, USER

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.mark.parametrize(
    "setup",
    [
        {},
        {"offers_change": True},
        {"prompts": False},
        {"prompts": False, "two_stage": True},
    ],
)
async def test_a_password_is_changed_saved_and_verified(netlab, setup):
    router = await netlab.boot(FakeHuawei, **setup)
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert (job["status"], job["verify_result"]) == ("succeeded", "verified"), job
    new = await netlab.current(account["id"])
    assert new != START and router.users[USER] == new
    router.reload()
    assert router.users[USER] == new  # it was saved, not only set
    assert router.users["pamxadmin"] == ADMIN
    in_commands = [x for x in router.typed if new in x and x != new]
    assert len(in_commands) == (0 if setup.get("prompts", True) else 1)


@pytest.mark.parametrize("setup", [{}, {"prompts": False}, {"two_stage": True}])
async def test_a_lost_password_is_reset_through_another_administrator(netlab, setup):
    router = await netlab.boot(FakeHuawei, **setup)
    account = await netlab.login(password="Not-The-Device-One-9")  # gitleaks:allow
    await netlab.helped_by(account, "pamxadmin", ADMIN)
    job = await netlab.rotate(account, "reconcile")
    assert job["status"] == "succeeded", job
    assert router.users[USER] == await netlab.current(account["id"])
    assert router.users["pamxadmin"] == ADMIN


async def test_a_user_the_device_does_not_have_is_not_created(netlab):
    router = await netlab.boot(FakeHuawei)
    account = await netlab.login("ghost")
    await netlab.helped_by(account, "pamxadmin", ADMIN)
    job = await netlab.rotate(account, "reconcile")
    assert job["status"] == "failed" and "no local user" in job["detail"], job
    assert "ghost" not in router.users


async def test_a_login_that_could_not_save_changes_nothing(netlab):
    router = await netlab.boot(FakeHuawei, level=1)
    job = await netlab.rotate(await netlab.login())
    assert job["status"] == "failed" and "privilege level 3" in job["detail"], job
    assert router.users[USER] == START


@pytest.mark.parametrize("helped", [False, True])
async def test_a_refused_password_leaves_the_old_one_in_use(netlab, helped):
    router = await netlab.boot(FakeHuawei, refuses="Error: The password is weak.")
    account = await netlab.login()
    if helped:
        await netlab.helped_by(account, "pamxadmin", ADMIN)
    job = await netlab.rotate(account, "reconcile" if helped else "rotate")
    assert job["status"] == "failed" and "password is weak" in job["detail"], job
    assert await netlab.current(account["id"]) == START == router.users[USER]


async def test_an_unclear_answer_is_settled_by_logging_in(netlab):
    router = await netlab.boot(FakeHuawei, faults={"local-user change-password": ["drop-after"]})
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert job["status"] == "succeeded", job
    assert router.users[USER] == await netlab.current(account["id"]) != START


async def test_when_saving_fails_the_old_password_is_put_back(netlab):
    full = "Error: The storage device is full."
    router = await netlab.boot(FakeHuawei, faults={"save": [full, full]})
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert job["status"] == "failed" and "rolled back" in job["detail"], job
    assert router.users[USER] == START == await netlab.current(account["id"])
