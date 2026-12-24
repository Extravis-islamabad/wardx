"""Huawei VRP over SSH: S-series, CloudEngine, AR and similar (ROTATION.md section 2).

- Change (self): ``local-user change-password`` in the user view. The device asks for the
  old and new passwords, so neither is ever part of a command.
- Reconcile: ``local-user X password`` in the AAA view, typed at its prompts as well. Older
  software has no such prompts and gets ``password irreversible-cipher <new>`` instead; it
  also serves an account's own change where ``change-password`` does not exist.
- The AAA command would CREATE a missing user, so the driver first requires that it exists.
- Two-stage configuration (CloudEngine) is committed.
- Persist: ``save``. Verify: a fresh SSH login as the account.

Prompts are those of the V200R023C00 command reference.
"""

from __future__ import annotations

import re

from src.core.enums import Platform, Protocol
from src.rotation.cli import CliError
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
from src.rotation.drivers.network_cli import (
    HUAWEI_STYLE,
    YES_NO,
    CliSession,
    first_line,
    open_cli,
    reason,
    typeable,
)
from src.rotation.drivers.network_users import list_users
from src.rotation.drivers.ssh_login import ssh_login
from src.rotation.policy import PasswordPolicy, platform_default

_USERNAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.@-]{0,63}$")
# Password hashes in configuration lines: never kept in a transcript.
_HASH = re.compile(r"\b(cipher\s+)\S+")
_ERROR = re.compile(r"^\s*Error\b.*", re.MULTILINE | re.IGNORECASE)
_UNSUPPORTED = re.compile(r"Error: ?(Unrecognized|Incomplete|Wrong parameter)", re.IGNORECASE)
_OLD = r"(old|original) password\s*:\s*\Z"
_NEW = r"enter (the )?(new )?password\s*:\s*\Z"
_CONFIRM = r"confirm (the )?(new )?password\s*:\s*\Z"
_COMMIT_FIRST = r"\[Y\(yes\)/N\(no\)[^\]]*\]\s*:?\s*\Z"
_FILE_NAME = r"file name[^\n]*:\s*\Z"
_SAVE_SECONDS = 90.0


class _Unsupported(Exception):
    """The software does not know this form of the command; no password was typed."""


class HuaweiVrpDriver:
    platform = Platform.HUAWEI_VRP
    protocols = frozenset({Protocol.SSH})
    capabilities = frozenset(
        {
            Capability.CHANGE_SELF,
            Capability.CHANGE_VIA_RECONCILE,
            Capability.VERIFY,
            Capability.PERSIST,
        }
    )
    default_policy: PasswordPolicy = platform_default(Platform.HUAWEI_VRP)

    async def connect(self, target: TargetRef, login: Credential, ctx: DriverContext) -> CliSession:
        session = await open_cli(target, login, ctx, HUAWEI_STYLE)
        try:
            await session.run("screen-length 0 temporary", timeout=ctx.command_timeout)
        except CliError as exc:
            await session.close()
            raise DriverError(self._done(session, ctx, Outcome.UNREACHABLE, reason(exc))) from exc
        return session

    async def change(
        self,
        session: CliSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        return await self._set(session, account, current, new, ctx)

    async def reconcile(
        self, session: CliSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        return await self._set(session, account, None, new, ctx)

    async def _set(
        self,
        session: CliSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        """Set the password: as the user itself when ``current`` is given, else in AAA."""
        if not _USERNAME.match(account.username):
            return StepResult(Outcome.REJECTED_BY_DEVICE, "unsupported user name")
        if not typeable(new):
            return StepResult(
                Outcome.REJECTED_BY_DEVICE,
                "the password has a character that cannot be typed on this device",
            )
        for secret in (current or "", new):
            ctx.transcript.add_secret(secret)
            session.cli.add_secret(secret)
        wait = ctx.command_timeout
        # Commands whose loss leaves the device unchanged come before any password is typed.
        sent: list[bool] = []
        try:
            text = await session.run("system-view", timeout=wait)
            if _ERROR.search(text):
                return self._done(
                    session,
                    ctx,
                    Outcome.REJECTED_BY_DEVICE,
                    f"{session.login.username} may not configure or save on this device "
                    "(privilege level 3 is needed)",
                )
            if current is not None:
                await session.run("return", timeout=wait)
                try:
                    command = "local-user change-password"
                    text = await self._dialogue(session, command, current, new, wait, sent)
                    return self._verdict(session, ctx, text, need="successfully")
                except _Unsupported:
                    await session.run("system-view", timeout=wait)
            return await self._set_in_aaa(session, account.username, current, new, ctx, sent)
        except CliError as exc:
            outcome = Outcome.AMBIGUOUS if sent else Outcome.UNREACHABLE
            return self._done(session, ctx, outcome, reason(exc))

    async def _set_in_aaa(
        self,
        session: CliSession,
        username: str,
        current: str | None,
        new: str,
        ctx: DriverContext,
        sent: list[bool],
    ) -> StepResult:
        wait = ctx.command_timeout
        found = await session.run(
            f"display current-configuration | include local-user {username} ", timeout=wait
        )
        # User names are not case-sensitive on VRP.
        known = {tuple(line.lower().split()[:2]) for line in found.splitlines()}
        if ("local-user", username.lower()) not in known:
            await self._leave(session, wait)
            return self._done(
                session,
                ctx,
                Outcome.REJECTED_BY_DEVICE,
                f"the device has no local user '{username}'; it is probably kept on a RADIUS "
                "or HWTACACS server, and must be changed there",
            )
        await session.run("aaa", timeout=wait)
        command = f"local-user {username} password"
        try:
            text = await self._dialogue(session, command, current, new, wait, sent)
        except _Unsupported:
            command = f"{command} irreversible-cipher {new}"
            sent.append(True)
            text = await self._dialogue(session, command, current, new, wait, sent)
        staged = text.rstrip().splitlines()[-1].startswith(("[~", "[*"))
        if staged and not _ERROR.search(text):
            text += await session.run("commit", timeout=wait)
        try:
            await self._leave(session, wait)
        except CliError:
            pass  # the device has already answered the change itself
        return self._verdict(session, ctx, text)

    @staticmethod
    async def _dialogue(
        session: CliSession,
        command: str,
        current: str | None,
        new: str,
        wait: float,
        sent: list[bool],
    ) -> str:
        """Run a password command, answering its questions; returns what the device said."""
        cli, said, typed_new = session.cli, "", False
        cli.send(command)
        for _ in range(6):
            which, text = await cli.expect(
                session.prompt, _OLD, _CONFIRM, _NEW, YES_NO, timeout=wait
            )
            said += text.partition("\n")[2] if not said else text
            if which == 0:
                if not typed_new and _UNSUPPORTED.search(said):
                    raise _Unsupported
                return said
            if which == 1 and current is not None:
                cli.send(current)
            elif which == 2 or (which == 3 and not typed_new):
                typed_new = True
                sent.append(True)
                cli.send(new)
            elif which == 4:  # the account's sessions will be logged out
                sent.append(True)
                cli.send("y")
            else:  # asked again (refused), or an old password PAMX does not have
                break
        cli.send("\x03", enter="")
        _, text = await cli.expect(session.prompt, timeout=wait)
        return f"{said}\nError: the device did not accept the answers\n{text}"

    @staticmethod
    async def _leave(session: CliSession, wait: float) -> None:
        """Back to the user view, dropping anything a failed commit left behind."""
        session.cli.send("return")
        which, _ = await session.cli.expect(session.prompt, _COMMIT_FIRST, timeout=wait)
        if which == 1:
            session.cli.send("n")
            await session.cli.expect(session.prompt, timeout=wait)

    def _verdict(
        self, session: CliSession, ctx: DriverContext, text: str, *, need: str = ""
    ) -> StepResult:
        if error := _ERROR.search(text):
            detail = error.group(0).strip()[:200]
            return self._done(session, ctx, Outcome.REJECTED_BY_DEVICE, detail)
        if need not in text:
            return self._done(session, ctx, Outcome.AMBIGUOUS, first_line(text))
        return self._done(session, ctx, Outcome.OK, "password set")

    async def persist(self, session: CliSession, ctx: DriverContext) -> StepResult:
        cli, wait = session.cli, max(ctx.command_timeout, _SAVE_SECONDS)
        text = ""
        try:
            cli.send("save")
            for _ in range(4):  # write?, sometimes a file name, and overwrite?
                which, part = await cli.expect(session.prompt, YES_NO, _FILE_NAME, timeout=wait)
                text += part
                if which == 0:
                    break
                cli.send("y" if which == 1 else "")
        except CliError as exc:
            return self._done(session, ctx, Outcome.AMBIGUOUS, reason(exc))
        if "successfully" in text and not _ERROR.search(text):
            return self._done(session, ctx, Outcome.OK, "configuration saved")
        return self._done(
            session, ctx, Outcome.REJECTED_BY_DEVICE, "the device did not save its configuration"
        )

    async def list_accounts(self, session: CliSession, ctx: DriverContext) -> list[FoundAccount]:
        return await list_users(self.platform, session, ctx)

    async def verify(
        self, target: TargetRef, account: AccountRef, secret: str, ctx: DriverContext
    ) -> StepResult:
        ctx.transcript.add_secret(secret)
        try:
            conn = await ssh_login(target, account.username, secret, timeout=ctx.connect_timeout)
        except DriverError as exc:
            return exc.result
        conn.close()
        return StepResult(Outcome.OK, f"logged in as {account.username}")

    @staticmethod
    def _done(session: CliSession, ctx: DriverContext, outcome: Outcome, detail: str) -> StepResult:
        ctx.transcript.write(_HASH.sub(r"\1****", session.cli.transcript))
        clean = _HASH.sub(r"\1****", ctx.transcript.redact(detail))
        return StepResult(outcome, clean, ctx.transcript.take(), channel="ssh")
