"""The NX-OS, Junos, FortiOS, PAN-OS and Comware drivers end to end against simulated devices
(no lab devices yet, so these drivers are lab-unverified)."""

from __future__ import annotations

import pytest

from tests.integration.rotation.fake_vendors import (
    FakeComware,
    FakeFortios,
    FakeJunos,
    FakeNxos,
    FakePanos,
)
from tests.integration.rotation.network_lab import ADMIN, START, USER

pytestmark = pytest.mark.asyncio(loop_scope="session")

VENDORS = [FakeNxos, FakeJunos, FakeFortios, FakePanos, FakeComware]
VARIANTS = [
    (FakeNxos, {}),
    (FakeNxos, {"asks": False}),
    (FakeJunos, {}),
    (FakeJunos, {"shell": True}),
    (FakeFortios, {}),
    (FakeFortios, {"asks": "7.2"}),
    (FakeFortios, {"asks": "7.6", "vdoms": True}),
    (FakePanos, {}),
    (FakeComware, {}),
    (FakeComware, {"wants_old": True}),
    (FakeComware, {"asks": False}),
]
# These take the password at a prompt; the others only as part of a command.
TYPED = {FakeJunos: {}, FakePanos: {}, FakeNxos: {"asks": True}, FakeComware: {"asks": True}}


def _name(value) -> str:
    if isinstance(value, dict):
        return "-".join(map(str, value.values())) or "plain"
    return value.platform if isinstance(value, type) else value.replace(" ", "-")


@pytest.mark.parametrize(("device", "setup"), VARIANTS, ids=_name)
async def test_a_password_is_changed_saved_and_verified(netlab, device, setup):
    box = await netlab.boot(device, **setup)
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert (job["status"], job["verify_result"]) == ("succeeded", "verified"), job
    new = await netlab.current(account["id"])
    assert new != START and box.users[USER] == new
    box.reload()
    assert box.users[USER] == new  # it was saved, not only set
    assert box.users["pamxadmin"] == ADMIN
    if device in TYPED and setup.get("asks", True):
        assert not [x for x in box.typed if new in x and x != new]


@pytest.mark.parametrize(
    ("device", "setup"), [v for v in VARIANTS if v[1].get("asks") != "7.2"], ids=_name
)
async def test_a_lost_password_is_reset_through_another_administrator(netlab, device, setup):
    box = await netlab.boot(
        device, **{**setup, "wants_old": False} if "wants_old" in setup else setup
    )
    account = await netlab.login(password="Not-The-Device-One-9")  # gitleaks:allow
    await netlab.helped_by(account, "pamxadmin", ADMIN)
    job = await netlab.rotate(account, "reconcile")
    assert job["status"] == "succeeded", job
    box.reload()
    assert box.users[USER] == await netlab.current(account["id"])
    assert box.users["pamxadmin"] == ADMIN


@pytest.mark.parametrize("device", VENDORS, ids=_name)
async def test_a_user_the_device_does_not_have_is_not_created(netlab, device):
    box = await netlab.boot(device)
    account = await netlab.login("ghost")
    await netlab.helped_by(account, "pamxadmin", ADMIN)
    job = await netlab.rotate(account, "reconcile")
    assert job["status"] == "failed" and "the device has no" in job["detail"], job
    assert "ghost" not in box.users


@pytest.mark.parametrize("device", VENDORS, ids=_name)
async def test_a_refused_password_leaves_the_old_one_in_use(netlab, device):
    said = {
        FakeNxos: "password is weak",
        FakeJunos: "error: minimum password length is 30",
        FakeFortios: "Password must be a minimum of 30 characters long",
        FakePanos: "Password must contain 3 special characters",
        FakeComware: " % Permission denied: the password is too simple.",
    }[device]
    box = await netlab.boot(device, refuses=said)
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert job["status"] == "failed" and said.strip() in job["detail"], job
    assert await netlab.current(account["id"]) == START == box.users[USER]


@pytest.mark.parametrize("device", VENDORS, ids=_name)
async def test_a_login_without_the_right_changes_nothing(netlab, device):
    box = await netlab.boot(device, admin=False)
    account = await netlab.login(password="Not-The-Device-One-9")  # gitleaks:allow
    await netlab.helped_by(account, "pamxadmin", ADMIN)
    job = await netlab.rotate(account, "reconcile")
    assert job["status"] == "failed" and "pamxadmin may not" in job["detail"], job
    assert box.users[USER] == START


@pytest.mark.parametrize(
    ("device", "setup"),
    [
        (FakeNxos, {"remote": {USER}}),
        (FakeNxos, {"remote_first": True}),
        (FakeJunos, {"remote_first": True}),
        (FakeFortios, {"remote": {USER}}),
        (FakePanos, {"remote": {USER}}),
    ],
    ids=_name,
)
async def test_a_user_kept_on_a_server_is_left_alone(netlab, device, setup):
    box = await netlab.boot(device, **setup)
    account = await netlab.login()
    await netlab.helped_by(account, "pamxadmin", ADMIN)
    job = await netlab.rotate(account, "reconcile")
    assert job["status"] == "failed" and "server" in job["detail"], job
    assert box.users[USER] == START


@pytest.mark.parametrize(
    ("device", "command"),
    [
        (FakeNxos, "change-password"),
        (FakeJunos, "commit and-quit"),
        (FakeFortios, "end"),
        (FakePanos, "set password"),
        (FakeComware, "password"),
    ],
    ids=_name,
)
async def test_an_unclear_answer_is_settled_by_logging_in(netlab, device, command):
    box = await netlab.boot(device, faults={command: ["drop-after"]})
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert job["status"] == "succeeded", job
    assert box.users[USER] == await netlab.current(account["id"]) != START


async def test_junos_waits_while_someone_else_is_configuring(netlab):
    box = await netlab.boot(FakeJunos, locked=True)
    job = await netlab.rotate(await netlab.login())
    assert "locked" in str(job), job
    assert box.users[USER] == START and "commit and-quit" not in box.typed


async def test_pan_os_commits_only_its_own_changes(netlab):
    box = await netlab.boot(FakePanos)
    account = await netlab.login()
    assert (await netlab.rotate(account))["status"] == "succeeded"
    assert box.committed_by == [USER] and "commit" not in box.typed


@pytest.mark.parametrize(
    ("device", "command"),
    [
        (FakeNxos, "copy running-config"),
        (FakePanos, "commit partial"),
        (FakeComware, "save force"),
    ],
    ids=_name,
)
async def test_when_saving_fails_the_old_password_is_put_back(netlab, device, command):
    box = await netlab.boot(device, faults={command: ["the disk is full"] * 2})
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert job["status"] == "failed" and "rolled back" in job["detail"], job
    assert box.users[USER] == START == await netlab.current(account["id"])
