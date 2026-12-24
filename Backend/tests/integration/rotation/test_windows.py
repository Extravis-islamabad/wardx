"""The driver for local Windows accounts.

Its rules run against a simulated host: a real SSH server that answers the script's requests.
The script itself runs on a real Windows, when WARDX_TEST_WINDOWS (host:port) names one with
the administrator ``pamxadmin`` (WARDX_TEST_WINDOWS_ADMIN); GitHub's tests do that on their
own Windows machine.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
from dataclasses import dataclass, field

import asyncssh
import pytest

from src.rotation.drivers.base import (
    AccountRef,
    Credential,
    DriverContext,
    Outcome,
    TargetRef,
    Transcript,
)
from src.rotation.drivers.windows import COMMAND, SCRIPT, WindowsDriver
from tests.integration.rotation.fake_cli import FakeCli
from tests.integration.rotation.network_lab import ADMIN, START, USER
from tests.integration.safes_support import tag

pytestmark = pytest.mark.asyncio(loop_scope="session")

driver = WindowsDriver()


@dataclass
class FakeWindows(FakeCli):
    platform = "windows"
    refuses_kbdint = True
    admins: tuple[str, ...] = ("pamxadmin",)
    uses: list[dict] = field(default_factory=list)
    refuses: str | None = None
    unread: list[str] = field(default_factory=list)

    async def _session(self, process: asyncssh.SSHServerProcess) -> None:
        assert process.command == COMMAND
        me = process.get_extra_info("username")
        script, ask = (base64.b64decode(x) for x in (await process.stdin.read()).split())
        assert script.decode() == SCRIPT
        answer = self._answer(me, json.loads(ask))
        fault = self.fault("set")
        if fault == "drop":
            process.channel.get_connection().abort()
            return
        line = b"PAMX:" + base64.b64encode(json.dumps(answer).encode())
        process.stdout.write(b"some profile noise\r\n" + line + b"\r\n")
        process.exit(0)

    def _answer(self, me: str, ask: dict) -> dict:
        if ask["op"] == "list":
            return {"users": [{"name": u, "admin": u in self.admins} for u in self.users]}
        name = ask["name"]
        if name not in self.users:
            return {"error": "no_user"}
        if self.uses:
            return {"error": "in_use", "uses": self.uses}
        if self.refuses:
            return {"error": self.refuses, "text": "something else"}
        if ask["old"] is None and me not in self.admins:
            return {"error": "80070005", "text": "Access is denied."}
        if ask["old"] is not None and ask["old"] != self.users[name]:
            return {"error": "80070056", "text": "wrong"}
        self.users[name] = self.saved[name] = ask["new"]
        return {"ok": True, "unread": self.unread}


async def test_an_account_changes_its_own_password(netlab):
    box = await netlab.boot(FakeWindows, unread=["services"])
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert (job["status"], job["verify_result"]) == ("succeeded", "verified"), job
    assert box.users[USER] == await netlab.current(account["id"]) != START
    assert "could not be checked" in str(job["steps"])


async def test_an_administrator_resets_a_lost_one(netlab):
    box = await netlab.boot(FakeWindows)
    account = await netlab.login(password="Not-The-Host-One-9")  # gitleaks:allow
    await netlab.helped_by(account, "pamxadmin", ADMIN)
    job = await netlab.rotate(account, "reconcile")
    assert job["status"] == "succeeded", job
    assert box.users[USER] == await netlab.current(account["id"])


@pytest.mark.parametrize(
    ("setup", "said"),
    [
        ({"uses": [{"kind": "service", "name": "Backup"}]}, "the service Backup"),
        ({"refuses": "800708c5"}, "rules on length"),
        ({"refuses": "domain_controller"}, "Active Directory target"),
        ({"refuses": "80004005"}, "something else (80004005)"),
    ],
)
async def test_what_windows_refuses_changes_nothing(netlab, setup, said):
    box = await netlab.boot(FakeWindows, **setup)
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert job["status"] == "failed" and said in job["detail"], job
    assert box.users[USER] == START == await netlab.current(account["id"])


async def test_a_lost_answer_is_settled_by_logging_in(netlab):
    box = await netlab.boot(FakeWindows, faults={"set": ["drop"]})
    account = await netlab.login()
    job = await netlab.rotate(account)
    assert job["status"] == "succeeded", job
    assert box.users[USER] == await netlab.current(account["id"]) != START


async def test_a_remote_desktop_target_changes_passwords_over_ssh(netlab):
    """The target's own port is remote desktop's; the SSH server is on api_port."""
    box = netlab.router = await FakeWindows({USER: START, "pamxadmin": ADMIN}).start()
    resp = await netlab.client.post(
        "/targets",
        headers=netlab.admin,
        json={
            "name": f"win-{tag()}", "address": "127.0.0.1", "platform": "windows",
            "protocol": "rdp", "api_port": box.port, "rotation_allowed": True,
        },
    )  # fmt: skip
    target = resp.json()["data"]
    assert resp.status_code == 201 and target["non_rotatable_reason"] is None, resp.text
    account = await netlab.account(password=START, target=target, username=USER, on_device=False)
    refused = await netlab.client.post(
        f"/accounts/{account['id']}/rotate", headers=netlab.admin, json={"reason": "test"}
    )
    assert refused.status_code == 409 and "host key" in refused.text, refused.text
    url = f"/targets/{target['id']}/host-key"
    probe = await netlab.client.post(f"{url}/probe", headers=netlab.admin)
    shown = probe.json()["data"]["presented_fingerprint"]
    assert shown == box.key.get_fingerprint("sha256")
    accept = await netlab.client.post(
        f"{url}/accept", headers=netlab.admin, json={"fingerprint": shown}
    )
    assert accept.status_code == 200, accept.text
    job = await netlab.rotate(account)
    assert job["status"] == "succeeded", job
    assert box.users[USER] == await netlab.current(account["id"]) != START


async def test_the_accounts_are_listed():
    box = await FakeWindows({USER: START, "pamxadmin": ADMIN}).start()
    try:
        key = box.key.export_public_key().decode()
        target = TargetRef("t", "w", "127.0.0.1", box.port, "windows", "ssh", key)
        session = await driver.connect(target, Credential("pamxadmin", ADMIN), _ctx())
        found = await driver.list_accounts(session, _ctx())
        await session.close()
        assert {(f.username, f.privileged) for f in found} == {(USER, False), ("pamxadmin", True)}
    finally:
        await box.stop()


# ── A real Windows ──

HOST = os.environ.get("WARDX_TEST_WINDOWS", "")
REAL_ADMIN = os.environ.get("WARDX_TEST_WINDOWS_ADMIN", "")
FIRST = "First-Passw0rd-#7k"  # gitleaks:allow
NEW = "Next-Passw0rd-'%8m"  # gitleaks:allow
real = pytest.mark.skipif(not HOST, reason="no Windows host (WARDX_TEST_WINDOWS)")


def _ctx() -> DriverContext:
    return DriverContext(Transcript([]), connect_timeout=30, command_timeout=30)


def _ps(script: str) -> str:
    # PowerShell 7 (GitHub's shell) hands down its own module path, which this one cannot use.
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    done = subprocess.run(  # noqa: S603
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],  # noqa: S607
        capture_output=True, text=True, timeout=60, check=False, env=env,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    return done.stdout


def _user() -> str:
    name = f"svc-{tag()}"[:20]
    _ps(
        f"$p = ConvertTo-SecureString '{FIRST}' -AsPlainText -Force;"
        f"New-LocalUser '{name}' -Password $p | Out-Null; Add-LocalGroupMember Users '{name}'"
    )
    return name


async def _target() -> TargetRef:
    host, port = HOST.split(":")
    key = await asyncssh.get_server_host_key(host, int(port))
    public = key.export_public_key().decode()
    return TargetRef("t", "win", host, 3389, "windows", "rdp", public, api_port=int(port))


async def _set(name: str, by: Credential, current: str | None, new: str = NEW):
    ctx = _ctx()
    session = await driver.connect(await _target(), by, ctx)
    try:
        account = AccountRef("a", name)
        if current is None:
            result = await driver.reconcile(session, account, new, ctx)
        else:
            result = await driver.change(session, account, current, new, ctx)
    finally:
        await session.close()
    assert not [s for s in (NEW, FIRST, REAL_ADMIN) if s in f"{result.detail}{result.transcript}"]
    return result


async def _works(name: str, password: str) -> bool:
    result = await driver.verify(await _target(), AccountRef("a", name), password, _ctx())
    assert result.outcome in (Outcome.OK, Outcome.AUTH_FAILED), result
    return result.ok


@real
async def test_real_an_ordinary_user_changes_its_own_password():
    name = _user()
    result = await _set(name, Credential(name, FIRST), FIRST)
    assert result.ok, result
    assert await _works(name, NEW) and not await _works(name, FIRST)


@real
async def test_real_an_administrator_resets_and_lists():
    name, admin = _user(), Credential("pamxadmin", REAL_ADMIN)
    result = await _set(name, admin, None)
    assert result.ok and "could not be checked" not in result.detail, result
    assert await _works(name, NEW)
    missing = await _set("pamx-nobody", admin, None)
    assert "no local account" in missing.detail, missing
    session = await driver.connect(await _target(), admin, _ctx())
    found = {f.username: f.privileged for f in await driver.list_accounts(session, _ctx())}
    await session.close()
    assert found["pamxadmin"] is True and found[name] is False


@real
async def test_real_what_may_not_change_does_not():
    name, admin = _user(), Credential("pamxadmin", REAL_ADMIN)
    other = _user()
    denied = await _set(name, Credential(other, FIRST), None)
    assert "access is denied" in denied.detail, denied
    _ps("net accounts /minpwlen:14")
    try:
        short = await _set(name, admin, None, "Sh0rt-x")
    finally:
        _ps("net accounts /minpwlen:0")
    assert "rules on length" in short.detail, short
    _ps(
        f"sc.exe create pamx-{name} binPath= 'C:\\Windows\\System32\\svchost.exe' "
        f"obj= '.\\{name}' password= '{FIRST}'"
    )
    _ps(
        f"$a = New-ScheduledTaskAction -Execute cmd.exe; Register-ScheduledTask -TaskName "
        f"'pamx-{name}' -Action $a -User '{name}' -Password '{FIRST}' | Out-Null"
    )
    used = await _set(name, admin, None)
    assert used.outcome == Outcome.BLOCKED_BY_DEPENDENTS, used
    assert f"the service pamx-{name}" in used.detail
    assert f"the scheduled task \\pamx-{name}" in used.detail
    assert await _works(name, FIRST)
