"""Password changers an administrator writes, end to end over real SSH."""

from __future__ import annotations

import re
from dataclasses import dataclass

import pytest

from src.contracts.dto.rotation.changer_dto import ChangerScript
from src.services.rotation.changer_service import check_script
from tests.integration.rotation.fake_vendors import FakeVendor
from tests.integration.rotation.network_lab import ADMIN, START, USER
from tests.integration.rotation.rotation_support import sql, tag

pytestmark = pytest.mark.asyncio(loop_scope="session")


@dataclass
class FakeAppliance(FakeVendor):
    """A device PAMX has no changer for."""

    platform = "generic"

    def prompt(self) -> str:
        return f"[{self.user}@appliance:~] "

    async def do(self, line: str) -> None:
        if line == "pager off":
            return
        if line == "password":
            old = await self.secret("Your password now: ")
            if old != self.users[self.user]:
                self.write("FAILED: wrong password\n")
                return
            new = await self.secret("New password: ")
            if self.refuses:
                self.write(self.refuses + "\n")
            elif new == await self.secret("New password again: "):
                self.users[self.user] = new
                self.write("Changed.\n")
        elif line.startswith("list "):
            self.write("".join(f"user={u}\n" for u in self.users if u == line.split()[1]))
        elif m := re.fullmatch(r"set user=(\S+) password='(\S+)'", line):
            self.users[m[1]] = m[2]
            self.write("Changed.\n")
        elif line == "list":
            self.write("name       role\n")
            self.write(
                "".join(f"user={u}   {'admin' if u != USER else 'plain'}\n" for u in self.users)
            )
        elif line == "store":
            self.saved = dict(self.users)
            self.write("Stored.\n")
        else:
            self.write(f"FAILED: {line} is not a command\n")


SCRIPT = {
    "prompt_ends": "]",
    "setup": ["pager off"],
    "change": [
        {"send": "password"},
        {"wait": "Your password now:", "send": "{current}"},
        {"wait": "New password:", "send": "{new}"},
        {"wait": "New password again:", "send": "{new}"},
    ],
    "reset": [
        {"send": "list {username}", "must_show": "user={username}"},
        {"send": "set user={username} password='{new}'"},
    ],
    "save": [{"send": "store", "must_show": "stored"}],
    "errors": ["FAILED"],
    "success": ["Changed."],
}


async def _write(netlab, script=SCRIPT) -> dict:
    asked = {"name": f"Appliance {tag()}", "script": script}
    resp = await netlab.client.post("/password-changers", headers=netlab.admin, json=asked)
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


async def _boot(netlab, script=SCRIPT, **setup) -> tuple[FakeAppliance, dict]:
    changer = await _write(netlab, script)
    box = await netlab.boot(FakeAppliance, **setup)
    where = f"/targets/{netlab.box['id']}"
    resp = await netlab.client.patch(
        where, headers=netlab.admin, json={"changer_id": changer["id"]}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["non_rotatable_reason"] is None
    return box, changer


async def test_a_written_changer_changes_saves_and_is_verified(netlab):
    box, _ = await _boot(netlab)
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert (job["status"], job["verify_result"]) == ("succeeded", "verified"), job
    new = await netlab.current(account["id"])
    box.reload()
    assert new != START and box.users == {USER: new, "pamxadmin": ADMIN}


async def test_a_lost_password_is_reset_with_the_reset_steps(netlab):
    box, _ = await _boot(netlab)
    account = await netlab.login(password="Not-The-Device-One-9")  # gitleaks:allow
    await netlab.helped_by(account, "pamxadmin", ADMIN)
    job = await netlab.rotate(account, "reconcile")
    assert job["status"] == "succeeded", job
    box.reload()
    assert box.users[USER] == await netlab.current(account["id"])


async def test_a_reset_stops_when_the_user_is_not_there(netlab):
    box, _ = await _boot(netlab)
    account = await netlab.login("ghost")
    await netlab.helped_by(account, "pamxadmin", ADMIN)
    job = await netlab.rotate(account, "reconcile")
    assert job["status"] == "failed" and "did not show 'user=ghost'" in job["detail"], job
    assert "ghost" not in box.users


async def test_a_refusal_leaves_the_old_password_in_use(netlab):
    box, _ = await _boot(netlab, refuses="FAILED: too simple")
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert job["status"] == "failed" and "too simple" in job["detail"], job
    assert await netlab.current(account["id"]) == START == box.users[USER]


async def test_a_script_that_changes_nothing_is_not_believed(netlab):
    """The device says "Changed." but the new password does not work: PAMX keeps the old one."""
    script = {**SCRIPT, "change": [{"send": "password {new}"}], "errors": [], "success": []}
    box, _ = await _boot(netlab, script)
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert job["status"] != "succeeded", job
    assert await netlab.current(account["id"]) == START == box.users[USER]


async def test_a_lost_connection_after_the_change_is_settled_by_logging_in(netlab):
    box, _ = await _boot(netlab)
    account = await netlab.login(password="Not-The-Device-One-9")  # gitleaks:allow
    await netlab.helped_by(account, "pamxadmin", ADMIN)
    box.faults = {"set user=": ["drop-after"]}
    job = await netlab.rotate(account, "reconcile")
    assert box.users[USER] != START
    assert job["status"] != "failed", job  # the new password is not thrown away


async def test_only_administrators_write_them_and_used_ones_stay(netlab, client, admin):
    _, changer = await _boot(netlab)
    where = f"/password-changers/{changer['id']}"
    assert (await client.delete(where, headers=admin)).status_code == 409
    listed = (await client.get("/password-changers", headers=admin)).json()["data"]
    assert next(c for c in listed if c["id"] == changer["id"])["target_count"] == 1
    assert next(c for c in listed if c["name"] == "Arista EOS")["script"]["errors"] == ["% "]
    assert {"Arista EOS", "VMware ESXi"} <= {c["name"] for c in listed}
    resp = await client.patch(
        where, headers=admin, json={"script": {**SCRIPT, "errors": ["FAILED", "% "]}}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["script"]["errors"] == ["FAILED", "% "]
    trail = await sql(
        "SELECT details FROM audit.events WHERE action = 'changer.update' AND object_id = :i",
        i=changer["id"],
    )
    assert trail


async def test_it_is_for_other_systems_over_ssh_only(netlab, client, admin):
    _, changer = await _boot(netlab)
    where = f"/targets/{netlab.box['id']}"
    for change in ({"platform": "linux"}, {"protocol": "https"}):
        assert (await client.patch(where, headers=admin, json=change)).status_code == 422
    resp = await client.patch(where, headers=admin, json={"platform": "linux", "changer_id": None})
    assert resp.status_code == 200, resp.text


@pytest.mark.parametrize(
    ("part", "says"),
    [
        ({"change": [], "reset": []}, "a change, a reset, or a list"),
        ({"setup": ["echo {new}"]}, "cannot be used in the setup"),
        ({"reset": [{"send": "set {username} {current} {new}"}]}, "{current} cannot be used"),
        ({"reset": [{"send": "set {new}"}]}, "never say {username}"),
        ({"change": [{"send": "password"}]}, "never type {new}"),
        ({"change": [{"wait": "x", "send": "{new}"}]}, "typed at the prompt"),
        ({"accounts": {"send": "list", "line": "user="}}, "has {username} once"),
        ({"change": [{"send": "{pasword} {new}"}]}, "{pasword} cannot be used"),
    ],
)
async def test_a_script_that_cannot_work_is_refused(client, admin, part, says):
    asked = {"name": f"Broken {tag()}", "script": {**SCRIPT, **part}}
    resp = await client.post("/password-changers", headers=admin, json=asked)
    assert resp.status_code == 422 and says in resp.text, resp.text


async def test_a_typed_line_cannot_hold_a_second_one(client, admin):
    script = {**SCRIPT, "setup": ["pager off\nreboot"]}
    resp = await client.post(
        "/password-changers", headers=admin, json={"name": f"Two {tag()}", "script": script}
    )
    assert resp.status_code == 422


async def test_the_starting_set_is_well_formed(client, admin):
    listed = (await client.get("/password-changers", headers=admin)).json()["data"]
    for changer in listed:
        check_script(ChangerScript.load(changer["script"]))
