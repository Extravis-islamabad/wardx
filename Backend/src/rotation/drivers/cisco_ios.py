"""Cisco IOS and IOS-XE over SSH (ROTATION.md section 2).

- Change: ``username X algorithm-type scrypt secret <new>`` in configuration mode, or
  ``username X secret <new>`` where the software is too old for that. IOS takes a user's
  password only on the command line, so ``archive / log config / hidekeys`` should be on.
- The command would CREATE a missing user, so the driver first requires that the user exists
  on the device and that logins are checked there rather than by a TACACS+ or RADIUS server.
- Reconcile: the same change, logged in as another administrator.
- Persist: ``copy running-config startup-config``.
- Verify: a fresh SSH login as the account.

A login that does not land in privileged mode needs the enable password, taken from the
account's template field ``enable_password``.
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
    CISCO_STYLE,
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
_HASH = re.compile(r"\b((?:secret|password)\s+\d+\s+)\S+")
# The device certainly did not take the command.
_REFUSED = re.compile(
    r"% ?(Invalid input|Incomplete command|Ambiguous command|Unknown command|Bad secrets"
    r"|Access denied|Authorization failed|Error in authentication|Invalid Password)"
    r"|Command authorization failed|Can ?not have both"
    r"|password (is )?too short|password not configured",
    re.IGNORECASE,
)
_UNSUPPORTED = re.compile(r"% ?(Invalid input|Ambiguous command)", re.IGNORECASE)
# Any other complaint: a line starting with % or ERROR that is not a syslog message.
_COMPLAINT = re.compile(r"^\s*(%(?! ?[A-Z0-9_]+-\d-)|ERROR\b)", re.MULTILINE)
_SAVE_SECONDS = 90.0


def _aaa_server(config: str) -> str | None:
    """The login method list that asks an AAA server first on the SSH (vty) lines, if any."""
    lists: dict[str, str] = {}
    used: set[str] = set()
    vty = False
    for raw in config.splitlines():
        line = raw.strip()
        if m := re.match(r"aaa authentication login (\S+) (.+)", line):
            lists[m.group(1)] = m.group(2)
        elif line.startswith("line "):
            vty = line.startswith("line vty")
            if vty:
                used.add("default")
        elif vty and (m := re.match(r"login authentication (\S+)", line)):
            used.add(m.group(1))
    if len(used) > 1:
        used.discard("default")
    return next((n for n in sorted(used) if lists.get(n, "").startswith("group ")), None)


class CiscoIosDriver:
    platform = Platform.CISCO_IOS
    protocols = frozenset({Protocol.SSH})
    capabilities = frozenset(
        {
            Capability.CHANGE_SELF,
            Capability.CHANGE_VIA_RECONCILE,
            Capability.VERIFY,
            Capability.PERSIST,
            Capability.ENABLE,
        }
    )
    default_policy: PasswordPolicy = platform_default(Platform.CISCO_IOS)

    async def connect(self, target: TargetRef, login: Credential, ctx: DriverContext) -> CliSession:
        """Log in, reach privileged mode and switch paging off."""
        if login.enable_secret:
            ctx.transcript.add_secret(login.enable_secret)
        session = await open_cli(target, login, ctx, CISCO_STYLE)
        try:
            why = None if session.landed.endswith("#") else await self._enable(session, ctx)
            if why is None:
                await session.run("terminal length 0", timeout=ctx.command_timeout)
        except CliError as exc:
            await session.close()
            raise DriverError(self._done(session, ctx, Outcome.UNREACHABLE, reason(exc))) from exc
        if why is not None:
            await session.close()
            raise DriverError(self._done(session, ctx, Outcome.REFUSED, why))
        return session

    @staticmethod
    async def _enable(session: CliSession, ctx: DriverContext) -> str | None:
        """Enter privileged mode, trying the enable password once; why it failed, or None."""
        who = session.login.username
        if not session.login.enable_secret:
            return (
                f"{who} has no privileged access and no enable password is stored. Give the "
                "account the 'Network device login' template and fill in Enable password, or "
                "use a privilege 15 user. Nothing was changed."
            )
        cli = session.cli
        cli.send("enable")
        which, text = await cli.expect(
            r"password:\s*\Z", session.prompt, timeout=ctx.command_timeout
        )
        if which == 0:
            cli.send(session.login.enable_secret)
            which, text = await cli.expect(
                session.prompt, r"password:\s*\Z", timeout=ctx.command_timeout
            )
            if which == 1:
                return f"The device refused the enable password stored for {who}"
        if text.rstrip().endswith("#"):
            return None
        return f"The device refused privileged mode for {who}"

    async def change(
        self,
        session: CliSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        return await self._set_secret(session, account, new, ctx)

    async def reconcile(
        self, session: CliSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        return await self._set_secret(session, account, new, ctx)

    async def _set_secret(
        self, session: CliSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        if not _USERNAME.match(account.username):
            return StepResult(Outcome.REJECTED_BY_DEVICE, "unsupported user name")
        if not typeable(new):
            return StepResult(
                Outcome.REJECTED_BY_DEVICE,
                "the password has a character that cannot be typed on this device",
            )
        ctx.transcript.add_secret(new)
        cli, wait, sent = session.cli, ctx.command_timeout, False
        cli.add_secret(new)
        try:
            why = await self._precheck(session, account.username, wait)
            if why is not None:
                return self._done(session, ctx, Outcome.REJECTED_BY_DEVICE, why)
            text = await session.run("configure terminal", timeout=wait)
            if "(config" not in text.splitlines()[-1]:
                # Another administrator holds the configuration lock: worth another try.
                locked = "lock" in text.lower()
                outcome = Outcome.UNREACHABLE if locked else Outcome.REJECTED_BY_DEVICE
                detail = f"no configuration mode: {first_line(text)}"
                return self._done(session, ctx, outcome, detail)
            sent = True
            for form in ("algorithm-type scrypt secret", "secret"):
                command = f"username {account.username} {form} {new}"
                text = await session.run(command, timeout=wait)
                if not _UNSUPPORTED.search(text):
                    break
        except CliError as exc:
            # Once the command was typed, the device may or may not have taken it.
            outcome = Outcome.AMBIGUOUS if sent else Outcome.UNREACHABLE
            return self._done(session, ctx, outcome, reason(exc))
        refused, complaint = _REFUSED.search(text), _COMPLAINT.search(text)
        try:
            await session.run("end", timeout=wait)
        except CliError:
            pass  # the device has already answered the change itself
        if refused:
            return self._done(session, ctx, Outcome.REJECTED_BY_DEVICE, first_line(text))
        if complaint:
            return self._done(session, ctx, Outcome.AMBIGUOUS, first_line(text))
        return self._done(session, ctx, Outcome.OK, "password set")

    @staticmethod
    async def _precheck(session: CliSession, username: str, wait: float) -> str | None:
        """Why the change must not be sent, or None. Only reads the configuration."""
        config = await session.run(
            f"show running-config | include ^username {username} |^aaa authentication login"
            "|^line |^ login authentication",
            timeout=wait,
        )
        if _REFUSED.search(config):
            return "the login may not read the device's configuration (privilege 15 is needed)"
        mine = [x for x in config.splitlines() if x.split()[:2] == ["username", username]]
        if not mine:
            return (
                f"the device has no local user '{username}'; it is probably kept on a TACACS+ "
                "or RADIUS server, and must be changed there"
            )
        if any(" password " in x for x in mine) and not any(" secret " in x for x in mine):
            return (
                f"'{username}' is stored the old way (username ... password). Change it once "
                "by hand to 'username ... secret', then PAMX can rotate it"
            )
        if name := _aaa_server(config):
            return (
                f"logins are checked by an AAA server first (method list '{name}'), so a new "
                "local password could not be verified"
            )
        return None

    async def persist(self, session: CliSession, ctx: DriverContext) -> StepResult:
        cli, wait = session.cli, max(ctx.command_timeout, _SAVE_SECONDS)
        text = ""
        try:
            cli.send("copy running-config startup-config")
            for _ in range(3):  # the file name, and on some models an overwrite warning
                which, part = await cli.expect(
                    r"startup-config\]\?\s*\Z", r"\[confirm\]\s*\Z", session.prompt, timeout=wait
                )
                text += part
                if which == 2:
                    break
                cli.send("")
        except CliError as exc:
            return self._done(session, ctx, Outcome.AMBIGUOUS, reason(exc))
        if "[OK]" in text and not re.search(r"%\s*Error|failed|busy", text, re.IGNORECASE):
            return self._done(session, ctx, Outcome.OK, "saved to startup-config")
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
