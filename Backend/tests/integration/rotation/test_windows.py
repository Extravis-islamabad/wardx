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
    # What each use was given, and how often it may fail to come back up.
    given: dict[str, str] = field(default_factory=dict)
    down: int = 0
    asked: list[dict] = field(default_factory=list, repr=False)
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
        self.asked.append(ask)
        if ask["op"] in ("uses", "update"):
            return self._use(ask)
        name = ask["name"]
        if name not in self.users:
            return {"error": "no_user"}
        if new := [u for u in self.uses if f"{u['kind']}:{u['name']}" not in ask["allow"]]:
            return {"error": "in_use", "uses": new}
        if self.refuses:
            return {"error": self.refuses, "text": "something else"}
        if ask["old"] is None and me not in self.admins:
            return {"error": "80070005", "text": "Access is denied."}
        if ask["old"] is not None and ask["old"] != self.users[name]:
            return {"error": "80070056", "text": "wrong"}
        self.users[name] = self.saved[name] = ask["new"]
        return {"ok": True, "unread": self.unread}

    def _use(self, ask: dict) -> dict:
        if ask["op"] == "uses":
            return {"found": self.uses, "unread": self.unread}
        if {"kind": ask["kind"], "name": ask["use"]} not in self.uses:
            return {"error": "not_used"}
        self.given[ask["use"]] = ask["new"]
        if self.down and ask["restart"]:
            self.down -= 1
            return {"error": "restart", "text": f"cannot start with {ask['new']}"}
        return {"ok": True}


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
    """A local user that may sign in through SSH (Windows Server 2025 asks for the group)."""
    name = _plain_user()
    _ps(
        "if (Get-LocalGroup 'OpenSSH Users' -ErrorAction SilentlyContinue) "
        f"{{ Add-LocalGroupMember 'OpenSSH Users' '{name}' }}"
    )
    return name


def _plain_user() -> str:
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
async def test_real_an_account_without_ssh_is_left_alone():
    config = _ps('Get-Content "$env:ProgramData/ssh/sshd_config"')
    if "\nallowgroups" not in config.lower():
        pytest.skip("this Windows lets everyone in through SSH")
    name = _plain_user()
    refused = await _set(name, Credential("pamxadmin", REAL_ADMIN), None)
    assert "OpenSSH Users" in refused.detail, refused


async def _use(name: str, op: str, *args, **kwargs):
    ctx = _ctx()
    session = await driver.connect(await _target(), Credential("pamxadmin", REAL_ADMIN), ctx)
    try:
        return await getattr(driver, op)(session, name, None, *args, ctx, **kwargs)
    finally:
        await session.close()


@real
async def test_real_dependencies_get_the_new_password():
    name = _user()
    service, task = ("service", f"pamx-{name}"), ("task", f"\\PAMX\\job {name}")
    _ps(
        f"sc.exe create pamx-{name} binPath= 'C:\\Windows\\System32\\svchost.exe' "
        f"obj= '.\\{name}' password= '{FIRST}'"
    )
    _ps(
        "$a = New-ScheduledTaskAction -Execute cmd.exe -Argument '/c exit 0'; "
        f"Register-ScheduledTask -TaskPath '\\PAMX\\' -TaskName 'job {name}' -Action $a "
        f"-User '{name}' -Password '{FIRST}' | Out-Null"
    )
    uses = [service, task]
    if "True" in _ps('Test-Path "$env:windir/System32/inetsrv/appcmd.exe"'):
        uses.append(("app_pool", f"pool-{name}"))
        _ps(
            f"Import-Module WebAdministration; New-WebAppPool 'pool-{name}' | Out-Null; "
            f"Set-ItemProperty 'IIS:\\AppPools\\pool-{name}' -Name processModel -Value "
            f"@{{identityType='SpecificUser'; userName='{name}'; password='{FIRST}'}}"
        )
    found = await _use(name, "uses")
    assert (set(found.found), found.unread) == (set(uses), ()), found

    ctx = _ctx()
    ctx.updated_after = frozenset(f"{kind}:{use}" for kind, use in uses)
    session = await driver.connect(await _target(), Credential("pamxadmin", REAL_ADMIN), ctx)
    changed = await driver.reconcile(session, AccountRef("a", name), NEW, ctx)
    await session.close()
    assert changed.ok, changed
    for use in uses:
        result, down = await _use(name, "update_use", use, NEW, restart=True, start=False)
        assert result.ok and not down, (use, result)
    # svchost is no service of its own: Windows signs in with the new password, then gives up.
    # With a wrong password it would say 1069, "the service did not start due to a logon failure".
    result, down = await _use(name, "update_use", service, NEW, restart=True, start=True)
    assert down and "did not start" in result.detail and NEW not in result.detail, result
    code = _ps(f"(Get-CimInstance Win32_Service -Filter \"Name='pamx-{name}'\").ExitCode").strip()
    assert code != "1069", code
    # Windows itself refuses to store a wrong password on a task.
    wrong, _ = await _use(name, "update_use", task, FIRST, restart=False, start=False)
    assert not wrong.ok
    gone, _ = await _use(name, "update_use", ("service", "Spooler"), NEW, restart=1, start=0)
    assert "does not run as this account" in gone.detail, gone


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
