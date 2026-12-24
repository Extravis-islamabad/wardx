"""What the network drivers share (NX-OS, Junos, FortiOS, PAN-OS, Comware).

A driver describes one conversation in ``apply``; this class checks the input, keeps every
password and hash out of the transcript, and turns the way the conversation ended into an
outcome. The order matters: until ``Step.sent`` is set, a lost connection has changed nothing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.core.enums import Protocol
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
    CliSession,
    PromptStyle,
    first_line,
    open_cli,
    reason,
    typeable,
)
from src.rotation.drivers.network_users import list_users
from src.rotation.drivers.ssh_login import ssh_login
from src.rotation.policy import PasswordPolicy, platform_default

_USERNAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.@-]{0,63}$")
_QUESTIONS = 6


class Refused(Exception):
    """The device did not take the change; the message is shown to the administrator."""

    outcome = Outcome.REJECTED_BY_DEVICE


class Busy(Refused):
    """Nothing was changed, and trying again later makes sense."""

    outcome = Outcome.UNREACHABLE


class Unclear(Refused):
    """The device may or may not have taken it: logging in will tell."""

    outcome = Outcome.AMBIGUOUS


@dataclass
class Step:
    username: str
    # The account's own password when it changes itself; None when another login resets it.
    current: str | None
    new: str
    wait: float
    sent: bool = False


class NetworkDriver:
    platform: str
    style: PromptStyle
    # Commands typed right after the login, to switch paging off.
    prelude: tuple[str, ...] = ()
    # Password hashes in configuration lines; group 1 stays in the transcript.
    hashes: re.Pattern[str]
    kept = ""
    protocols = frozenset({Protocol.SSH})
    capabilities = frozenset(
        {
            Capability.CHANGE_SELF,
            Capability.CHANGE_VIA_RECONCILE,
            Capability.VERIFY,
            Capability.PERSIST,
        }
    )

    @property
    def default_policy(self) -> PasswordPolicy:
        return platform_default(self.platform)

    # ── What a driver fills in ──

    async def apply(self, session: CliSession, step: Step) -> None:
        """Change the password, or raise Refused, Busy or Unclear."""
        raise NotImplementedError

    async def save(self, session: CliSession, wait: float) -> str:
        """Make the change survive a restart; what was done, or raise Refused."""
        return self.kept

    # ── The driver interface ──

    async def connect(self, target: TargetRef, login: Credential, ctx: DriverContext) -> CliSession:
        session = await open_cli(target, login, ctx, self.style)
        try:
            await self.prepare(session, ctx.command_timeout)
        except CliError as exc:
            await session.close()
            raise DriverError(self._done(session, ctx, Outcome.UNREACHABLE, reason(exc))) from exc
        return session

    async def prepare(self, session: CliSession, wait: float) -> None:
        for command in self.prelude:
            await session.run(command, timeout=wait)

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
        step = Step(account.username, current, new, ctx.command_timeout)
        try:
            await self.apply(session, step)
        except Refused as exc:
            return self._done(session, ctx, exc.outcome, str(exc))
        except CliError as exc:
            outcome = Outcome.AMBIGUOUS if step.sent else Outcome.UNREACHABLE
            return self._done(session, ctx, outcome, reason(exc))
        return self._done(session, ctx, Outcome.OK, "password set")

    async def persist(self, session: CliSession, ctx: DriverContext) -> StepResult:
        try:
            detail = await self.save(session, ctx.command_timeout)
        except Refused as exc:
            return self._done(session, ctx, exc.outcome, str(exc))
        except CliError as exc:
            return self._done(session, ctx, Outcome.AMBIGUOUS, reason(exc))
        return self._done(session, ctx, Outcome.OK, detail)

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

    # ── Conversation ──

    @staticmethod
    async def ask(
        session: CliSession,
        command: str,
        answers: list[tuple[str, str | None]],
        wait: float,
        step: Step | None = None,
    ) -> str:
        """Type a command and answer its questions, each at most once; what the device said.

        ``answers`` pairs a pattern with its answer. None, or a question asked again, means
        there is no answer: the command is stopped and Refused is raised. With ``step``, the
        change counts as sent once the new password is typed."""
        cli = session.cli
        cli.send(command)
        said, given = "", set()
        for _ in range(_QUESTIONS):
            which, text = await cli.expect(session.prompt, *(p for p, _ in answers), timeout=wait)
            said += text if said else text.partition("\n")[2]
            if which == 0:
                return said
            answer = answers[which - 1][1]
            if answer is None or which in given:
                break
            given.add(which)
            if step is not None and answer == step.new:
                step.sent = True
            cli.send(answer)
        cli.send("\x03", enter="")
        await cli.expect(session.prompt, timeout=wait)
        lines = [x.strip() for x in said.splitlines()[:-1] if x.strip()]
        raise Refused((lines[-1] if lines else "the device did not accept the answers")[:200])

    @staticmethod
    async def quietly(session: CliSession, *commands: str, wait: float) -> None:
        """Tidy up after an answer was already given: a lost connection no longer matters."""
        try:
            for command in commands:
                await session.run(command, timeout=wait)
        except CliError:
            pass

    @staticmethod
    def complaint(pattern: re.Pattern[str], text: str) -> str | None:
        """The line that ``pattern`` finds in what the device said."""
        found = pattern.search(text)
        if found is None:
            return None
        start = text.rfind("\n", 0, found.start()) + 1
        return first_line(text[start:])

    def _done(
        self, session: CliSession, ctx: DriverContext, outcome: Outcome, detail: str
    ) -> StepResult:
        ctx.transcript.write(self.hashes.sub(r"\1****", session.cli.transcript))
        clean = self.hashes.sub(r"\1****", ctx.transcript.redact(detail))
        return StepResult(outcome, clean, ctx.transcript.take(), channel="ssh")
