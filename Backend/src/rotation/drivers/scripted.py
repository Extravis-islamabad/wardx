"""A changer an administrator wrote, played line by line over SSH (ROTATION.md §19).

A line is typed once the text before it shows, or the device's prompt. All texts are plain,
never patterns. The engine's own checks stay: whatever the script claims, the new password
counts only once a fresh login with it works.
"""

from __future__ import annotations

import re

from src.contracts.dto.rotation.changer_dto import ChangerScript, ScriptLine
from src.core.enums import Platform
from src.rotation.cli import CliError
from src.rotation.drivers.base import (
    Capability,
    DriverContext,
    DriverError,
    FoundAccount,
    Outcome,
    StepResult,
)
from src.rotation.drivers.network_cli import CliSession, PromptStyle, first_line, reason
from src.rotation.drivers.network_driver import NetworkDriver, Refused, Step, Unclear
from src.rotation.drivers.network_users import refuse, said_by

_LINE_KEPT = 500
PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _style(ends: str) -> PromptStyle:
    """host#  user@host:~$  [root@host:~]  (host) # : a first word or a [bracket], then one of
    the ending characters. Later prompts only have to begin the same way."""
    end = "[" + re.escape(ends) + "]"
    return PromptStyle(rf"^(\[[^\]\n]*|[^\s\[]\S*?)\]?\s?{end}[ ]?\Z", rf"^NAME[^\n]*{end}[ ]?\Z")


def _question(text: str) -> str:
    # On a line after the one that was typed, whose echo may hold the same words.
    return rf"\n[^\n]*{re.escape(text)}[^\n]*\Z"


def _line_of(looks_like: str) -> re.Pattern[str]:
    """username {username} role {any}: spaces match any run of them."""
    words = {"username": r"[\"']?(?P<name>[^\s\"',:;]+)[\"']?", "any": r"\S+"}
    out, at = [], 0
    for m in PLACEHOLDER.finditer(looks_like):
        out += [looks_like[at : m.start()], m]
        at = m.end()
    out.append(looks_like[at:])
    return re.compile(
        r"^\s*"
        + "".join(
            words[p[1]] if isinstance(p, re.Match) else r"\s+".join(map(re.escape, p.split(" ")))
            for p in out
        ),
        re.IGNORECASE,
    )


class ScriptedDriver(NetworkDriver):
    platform = Platform.GENERIC
    hashes = re.compile(r"(\$\w{1,2}\$)\S+")

    def __init__(self, script: ChangerScript) -> None:
        self._script = script
        self.style = _style(script.prompt_ends)
        self.prelude = script.setup
        # Discovery asks before it offers to list accounts.
        self.can_list = script.accounts is not None
        able = {Capability.VERIFY}
        if script.change:
            able.add(Capability.CHANGE_SELF)
        if script.reset:
            able.add(Capability.CHANGE_VIA_RECONCILE)
        if script.save:
            able.add(Capability.PERSIST)
        self.capabilities = frozenset(able)

    async def apply(self, session: CliSession, step: Step) -> None:
        own = step.current is not None
        lines = self._script.change if own else self._script.reset
        if not lines:
            raise Refused("this password changer has no steps for that")
        if own and not step.current.isprintable():
            raise Refused("the stored password cannot be typed on this device")
        said = await self._play(session, lines, step, step.wait)
        if self._script.success and not self._find(self._script.success, said):
            raise Unclear("the device did not confirm the change")

    async def save(self, session: CliSession, wait: float) -> str:
        await self._play(session, self._script.save, Step("", None, "", wait), wait)
        return "saved"

    async def list_accounts(self, session: CliSession, ctx: DriverContext) -> list[FoundAccount]:
        how = self._script.accounts
        try:
            text = await said_by(session, how.send, ctx.command_timeout)
        except CliError as exc:
            detail = f"could not list the accounts: {reason(exc)}"
            raise DriverError(StepResult(Outcome.UNREACHABLE, detail)) from exc
        if error := self._find(self._script.errors, text):
            raise refuse(f"the accounts could not be listed: {error}")
        looks_like = _line_of(how.line)
        found: dict[str, bool] = {}
        for line in text.replace("\r", "\n").splitlines():
            if m := looks_like.match(line[:_LINE_KEPT]):
                # Without the name itself: "netadmin" is no sign of an administrator.
                rest = f"{line[: m.start('name')]}\n{line[m.end('name') :]}".lower()
                admin = how.admin is not None and how.admin.lower() in rest
                found[m["name"]] = found.get(m["name"], False) or admin
        return [FoundAccount(name, admin) for name, admin in found.items()]

    async def _play(
        self,
        session: CliSession,
        lines: tuple[ScriptLine, ...],
        step: Step,
        wait: float,
    ) -> str:
        values = {"username": step.username, "current": step.current or "", "new": step.new}

        def fill(text: str) -> str:
            return PLACEHOLDER.sub(lambda m: values[m[1]], text)

        said = ""
        for number, line in enumerate(lines, 1):
            step.sent = step.sent or "{new}" in line.send
            session.cli.send(fill(line.send))
            following = lines[number].wait if number < len(lines) else None
            patterns = [session.prompt, *([_question(following)] if following else ())]
            which, text = await session.cli.expect(*patterns, timeout=wait)
            answer = text.partition("\n")[2]
            said += answer
            if error := self._find(self._script.errors, answer):
                await self._abandon(session, wait, at_prompt=which == 0)
                raise Refused(error)
            if line.must_show and fill(line.must_show).lower() not in answer.lower():
                await self._abandon(session, wait, at_prompt=which == 0)
                raise Refused(f"line {number}: the device did not show '{fill(line.must_show)}'")
            if following and which == 0:
                problem = f"line {number + 1}: the device did not ask for '{following}'"
                raise Unclear(problem) if step.sent else Refused(problem)
        return said

    @staticmethod
    def _find(texts: tuple[str, ...], answer: str) -> str | None:
        """The line of the answer that holds one of the texts."""
        low = answer.lower()
        for text in texts:
            if (at := low.find(text.lower())) >= 0:
                return first_line(answer[answer.rfind("\n", 0, at) + 1 :])
        return None

    @staticmethod
    async def _abandon(session: CliSession, wait: float, *, at_prompt: bool) -> None:
        if at_prompt:
            return
        try:
            session.cli.send("\x03", enter="")
            await session.cli.expect(session.prompt, timeout=wait)
        except CliError:
            pass  # the session is closed next anyway
