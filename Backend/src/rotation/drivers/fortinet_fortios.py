"""Fortinet FortiOS over SSH (ROTATION.md section 2).

``config system admin`` / ``edit X`` / ``set password`` / ``end``, for an account's own change
and for a reset through another administrator. The dialogue differs by version:

- 7.0 and earlier take the new password alone;
- 7.2 and later want the old one after it (``set password <new> <old>``);
- 7.6.3 and later ask for "the current administrator password" at a prompt.

The new password is part of the command: FortiOS offers no other way. ``edit`` would CREATE a
missing administrator, so a new entry is abandoned. The device saves by itself, unless
``cfg-save`` was set to manual or revert.
"""

from __future__ import annotations

import re

from src.core.enums import Platform
from src.rotation.drivers.network_cli import CliSession, PromptStyle
from src.rotation.drivers.network_driver import NetworkDriver, Refused, Step

_ERROR = re.compile(
    r"command fail|command parse error|unknown action|return code|\berror\b|incorrect"
    r"|invalid|do(es)? not match|not permitted|policy|must (contain|be|have)|too short",
    re.IGNORECASE,
)
_NO_COMMAND = re.compile(r"command parse error|unknown action|return code -61", re.IGNORECASE)
_MORE = r"--More--\s*\Z"
_CURRENT = r"(current|old)[^\n]*password[^\n:]*:\s*\Z"


class FortinetFortiosDriver(NetworkDriver):
    platform = Platform.FORTINET_FORTIOS
    # "FGT # " or "FGT $ ", and "FGT (admin) # " inside a configuration section.
    style = PromptStyle(
        r"^([\w.\-]+)(?: \([^)\n]*\))? [#$][ ]?\Z",
        r"^NAME[^\s#$]*(?: \([^)\n]*\))? [#$][ ]?\Z",
    )
    hashes = re.compile(r"\b(ENC\s+)\S+")
    kept = "not needed: the device saves by itself"

    async def apply(self, session: CliSession, step: Step) -> None:
        why = await self._attempt(session, step, step.new)
        if why and step.current is not None:
            why = await self._attempt(session, step, f"{step.new} {step.current}")
        if why:
            raise Refused(why)

    async def _attempt(self, session: CliSession, step: Step, words: str) -> str | None:
        """One go at it; what the device said against it, or None."""
        wait = step.wait
        text = await session.run("config system admin", timeout=wait)
        if _NO_COMMAND.search(text):  # with virtual domains, it is under the global section
            await session.run("config global", timeout=wait)
            text = await session.run("config system admin", timeout=wait)
        if _ERROR.search(text):
            await self._leave(session, wait)
            raise Refused(f"{session.login.username} may not manage administrators")
        try:
            text = await session.run(f"edit {step.username}", timeout=wait)
            if "new entry" in text:
                raise Refused(f"the device has no administrator '{step.username}'")
            if _ERROR.search(text):
                raise Refused(self.complaint(_ERROR, text))
            if "set remote-auth enable" in await self._pages(session, "show", wait):
                raise Refused(
                    f"'{step.username}' signs in through a remote server, and must be changed there"
                )
            text = await self.ask(
                session, f"set password {words}", [(_CURRENT, session.login.secret)], wait
            )
        except Refused:
            await self._leave(session, wait)
            raise
        if why := self.complaint(_ERROR, text):
            await self._leave(session, wait)
            return why
        step.sent = True
        text = await session.run("end", timeout=wait)
        why = self.complaint(_ERROR, text)
        if why:
            step.sent = False
        await self._leave(session, wait)
        return why

    @staticmethod
    async def _pages(session: CliSession, command: str, wait: float) -> str:
        said = ""
        session.cli.send(command)
        for _ in range(50):
            which, text = await session.cli.expect(session.prompt, _MORE, timeout=wait)
            said += text
            if which == 0:
                break
            session.cli.send(" ", enter="")
        return said

    @staticmethod
    async def _leave(session: CliSession, wait: float) -> None:
        """Back to the top, dropping whatever was not ended."""
        text = await session.run("", timeout=wait)
        for _ in range(4):
            here = text.rstrip().splitlines()[-1] if text.strip() else ""
            if "(" not in here:
                return
            text = await session.run("end" if "(global)" in here else "abort", timeout=wait)
