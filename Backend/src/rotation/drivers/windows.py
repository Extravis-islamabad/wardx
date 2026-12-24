"""Local Windows accounts over OpenSSH, which is part of Windows (ROTATION.md section 2).

The target may be a remote desktop one: PAMX then reaches the same machine's SSH server on
``api_port`` (22 unless set) for password changes, and pins its host key like Linux's. A short
PowerShell script does the work; the request with the passwords goes to its standard input.

An account changes itself with its old and new password; a reconcile account has to be an
administrator. An account that runs a service, a scheduled task or an IIS application pool is
left alone, unless those are registered as its dependencies and get the new password next.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

import asyncssh

from src.contracts.dto.rotation.dependency_dto import FoundUsesDTO
from src.core.enums import Platform, Protocol
from src.rotation.drivers.base import (
    AccountRef,
    Capability,
    Credential,
    DriverContext,
    DriverError,
    FoundAccount,
    Outcome,
    StepResult,
    TargetRef,
)
from src.rotation.drivers.linux import LinuxSession
from src.rotation.drivers.registry import ssh_port
from src.rotation.drivers.ssh_login import ssh_login
from src.rotation.policy import PasswordPolicy, platform_default

SCRIPT = Path(__file__).with_name("windows_script.ps1").read_text("utf-8")
# The script itself is longer than cmd.exe allows a command to be, so it is sent as the first
# line of the input.
_LOADER = (
    "$ErrorActionPreference='Stop';"
    "Invoke-Expression ([Text.Encoding]::UTF8.GetString("
    "[Convert]::FromBase64String([Console]::In.ReadLine())))"
)
COMMAND = "powershell.exe -NoLogo -NoProfile -NonInteractive -EncodedCommand " + (
    base64.b64encode(_LOADER.encode("utf-16-le")).decode()
)
_USERNAME = re.compile(
    r'^[^\s"/\\\[\]:;|=,+*?<>@\x00-\x1f]([^"/\\\[\]:;|=,+*?<>@\x00-\x1f]{0,19})$'
)
_SECONDS = 60.0  # PowerShell alone can take ten to start on a busy machine
_RESTART_SECONDS = 150.0  # a service may take long to stop and start
_ANSWER = "PAMX:"
_USES = {"service": "the service", "task": "the scheduled task", "app_pool": "the IIS pool"}
_WHY = {
    "no_user": "there is no local account with this name",
    "800708ad": "there is no local account with this name",
    "no_ssh": "it may not sign in through SSH here, so its new password could not be checked; "
    "add it to the group OpenSSH Users first. Nothing was changed",
    "not_used": "it does not run as this account (any more)",
    "domain_controller": "this is a domain controller; use an Active Directory target",
    "800708c5": "Windows refused the password: its rules on length, complexity, history or "
    "minimum age were not met",
    "80070056": "Windows refused the current password",
    "80070005": "access is denied; the reconcile account has to be an administrator",
}


def _ssh(target: TargetRef) -> TargetRef:
    return replace(target, port=ssh_port(target) or target.port)


def _line(data: bytes) -> bytes:
    return base64.b64encode(data) + b"\n"


def request(op: str, **fields: Any) -> bytes:
    """What goes to the script's standard input."""
    return _line(SCRIPT.encode()) + _line(json.dumps({"op": op, **fields}).encode())


def answer_of(output: str) -> dict[str, Any] | None:
    for line in output.splitlines():
        if line.startswith(_ANSWER):
            try:
                found = json.loads(base64.b64decode(line[len(_ANSWER) :].strip()))
            except (binascii.Error, ValueError):
                return None
            return found if isinstance(found, dict) else None
    return None


class _NoAnswer(Exception):
    def __init__(self, detail: str, *, sent: bool) -> None:
        super().__init__(detail)
        self.sent = sent


class WindowsDriver:
    platform = Platform.WINDOWS
    protocols = frozenset({Protocol.SSH, Protocol.RDP})
    capabilities = frozenset(
        {Capability.CHANGE_SELF, Capability.CHANGE_VIA_RECONCILE, Capability.VERIFY}
    )
    default_policy: PasswordPolicy = platform_default(Platform.WINDOWS)

    async def connect(
        self, target: TargetRef, login: Credential, ctx: DriverContext
    ) -> LinuxSession:
        ctx.transcript.add_secret(login.secret)
        conn = await ssh_login(
            _ssh(target), login.username, login.secret, timeout=ctx.connect_timeout
        )
        ctx.transcript.write(f"[connected to {target.name} as {login.username}]\n")
        return LinuxSession(login, conn)

    async def _ask(
        self,
        session: LinuxSession,
        ctx: DriverContext,
        op: str,
        *,
        seconds: float = _SECONDS,
        **fields: Any,
    ) -> dict:
        """Run the script with one request; its answer, or _NoAnswer."""
        try:
            process = await session.conn.create_process(COMMAND, encoding=None)
        except (OSError, asyncssh.Error) as exc:
            raise _NoAnswer(f"could not start PowerShell: {exc}", sent=False) from exc
        try:
            process.stdin.write(request(op, **fields))
            process.stdin.write_eof()
            done = await asyncio.wait_for(process.wait(), max(ctx.command_timeout, seconds))
        except (TimeoutError, OSError, asyncssh.Error) as exc:
            raise _NoAnswer(f"PowerShell did not answer: {exc or 'timeout'}", sent=True) from exc
        found = answer_of((done.stdout or b"").decode("utf-8", "replace"))
        if found is None:
            text = (done.stderr or b"").decode("utf-8", "replace").strip()
            ctx.transcript.write(text[:2000])
            raise _NoAnswer("PowerShell gave no usable answer", sent=True)
        return found

    async def change(
        self,
        session: LinuxSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        return await self._set(session, account, current, new, ctx)

    async def reconcile(
        self, session: LinuxSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        return await self._set(session, account, None, new, ctx)

    async def _set(
        self,
        session: LinuxSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        def result(outcome: Outcome, detail: str) -> StepResult:
            return StepResult(
                outcome, ctx.transcript.redact(detail), ctx.transcript.take(), channel="ssh"
            )

        if not _USERNAME.match(account.username):
            detail = f"{account.username!r} is not the name of a local Windows account"
            return result(Outcome.REJECTED_BY_DEVICE, detail)
        for secret in (current or "", new):
            ctx.transcript.add_secret(secret)
        how = "with its own password" if current is not None else "as an administrator"
        ctx.transcript.write(f">>> set the password of {account.username} {how} (PowerShell)\n")
        try:
            said = await self._ask(
                session,
                ctx,
                "set",
                name=account.username,
                old=current,
                new=new,
                allow=sorted(ctx.updated_after),
            )
        except _NoAnswer as exc:
            return result(Outcome.AMBIGUOUS if exc.sent else Outcome.UNREACHABLE, str(exc))
        if said.get("ok"):
            unread = ", ".join(map(str, said.get("unread") or []))
            note = f" (its use by {unread} could not be checked)" if unread else ""
            return result(Outcome.OK, f"password set{note}")
        code = str(said.get("error"))
        if code == "in_use":
            uses = ", ".join(
                f"{_USES.get(u.get('kind'), 'the')} {u.get('name')}" for u in said.get("uses", [])
            )
            detail = (
                f"{account.username} runs {uses[:600]}. Nothing was changed. Add what should get "
                "the new password under the account's dependencies."
            )
            return result(Outcome.BLOCKED_BY_DEPENDENTS, detail)
        return result(Outcome.REJECTED_BY_DEVICE, self._why(said)[:600])

    async def uses(
        self, session: LinuxSession, username: str, domain: str | None, ctx: DriverContext
    ) -> FoundUsesDTO:
        """What runs as the account on this host. ``domain``: the DNS name of a domain
        account's domain; None for an account of the host itself."""
        try:
            said = await self._ask(session, ctx, "uses", name=username, domain=domain)
        except _NoAnswer as exc:
            raise DriverError(StepResult(Outcome.UNREACHABLE, str(exc))) from exc
        if "found" not in said:
            why = self._why(said)
            raise DriverError(StepResult(Outcome.REJECTED_BY_DEVICE, f"{username}: {why}"))
        return FoundUsesDTO(
            tuple((str(u["kind"]), str(u["name"])) for u in said["found"]),
            tuple(map(str, said.get("unread") or [])),
        )

    async def update_use(
        self,
        session: LinuxSession,
        username: str,
        domain: str | None,
        use: tuple[str, str],
        new: str,
        ctx: DriverContext,
        *,
        restart: bool,
        start: bool,
    ) -> tuple[StepResult, bool]:
        """Give what runs as the account its new password. The second value: a service that
        has it but may be down now (pass it back as ``start`` when trying again)."""
        ctx.transcript.add_secret(new)
        kind, name = use
        try:
            said = await self._ask(
                session, ctx, "update", seconds=_RESTART_SECONDS, name=username, domain=domain,
                kind=kind, use=name, new=new, restart=restart, start=start,
            )  # fmt: skip
        except _NoAnswer as exc:
            outcome = Outcome.AMBIGUOUS if exc.sent else Outcome.UNREACHABLE
            down = start or (exc.sent and restart and kind == "service")
            return StepResult(outcome, ctx.transcript.redact(str(exc))), down
        if said.get("ok"):
            return StepResult(Outcome.OK, "has the new password"), False
        failed_restart = said.get("error") == "restart"
        why = self._why(said)
        detail = f"has the new password but did not start: {why}" if failed_restart else why
        result = StepResult(Outcome.REJECTED_BY_DEVICE, ctx.transcript.redact(detail)[:600])
        return result, start or failed_restart

    @staticmethod
    def _why(said: dict) -> str:
        code = str(said.get("error"))
        return _WHY.get(code) or f"{said.get('text') or 'unknown error'} ({code})"

    async def persist(self, session: LinuxSession, ctx: DriverContext) -> StepResult:
        return StepResult(Outcome.OK, "not needed on Windows")

    async def verify(
        self, target: TargetRef, account: AccountRef, secret: str, ctx: DriverContext
    ) -> StepResult:
        ctx.transcript.add_secret(secret)
        try:
            conn = await ssh_login(
                _ssh(target), account.username, secret, timeout=ctx.connect_timeout
            )
        except DriverError as exc:
            return exc.result
        conn.close()
        return StepResult(Outcome.OK, f"logged in as {account.username}")

    async def list_accounts(self, session: LinuxSession, ctx: DriverContext) -> list[FoundAccount]:
        try:
            said = await self._ask(session, ctx, "list")
        except _NoAnswer as exc:
            raise DriverError(StepResult(Outcome.UNREACHABLE, str(exc))) from exc
        if "users" not in said:
            code = str(said.get("error"))
            detail = f"could not list the accounts: {_WHY.get(code) or said.get('text') or code}"
            raise DriverError(StepResult(Outcome.REJECTED_BY_DEVICE, detail[:600]))
        return [FoundAccount(str(u["name"]), bool(u["admin"])) for u in said["users"]]
