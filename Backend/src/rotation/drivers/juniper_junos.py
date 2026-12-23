"""Juniper Junos over SSH (ROTATION.md section 2).

Self and reconcile are the same: ``set ... authentication plain-text-password`` in an
exclusive configuration session, typed at its prompts, then ``commit and-quit``. Nothing is in
force before the commit, and the commit is also what keeps it, so there is no saving step.
The set command would CREATE a missing user, so the user has to exist first.
"""

from __future__ import annotations

import re

from src.core.enums import Platform
from src.rotation.drivers.network_cli import CliSession, PromptStyle
from src.rotation.drivers.network_driver import Busy, NetworkDriver, Refused, Step, Unclear

_ERROR = re.compile(r"^\s*(error:|unknown command|syntax error|invalid )", re.I | re.M)
_COMMIT_SECONDS = 240.0
_LEAVE = r"exit with uncommitted changes\?[^\n]*\Z"


class JuniperJunosDriver(NetworkDriver):
    platform = Platform.JUNIPER_JUNOS
    # user@host> in operational mode, user@host# when configuring; root lands in a shell (%).
    style = PromptStyle(
        r"^((?:[\w.\-]+@)?[\w.\-]+)(?::[^\s>#%]*)?\s?[>#%][ ]?\Z",
        r"^NAME[^\s>#%]*(?::[^\s>#%]*)?\s?[>#%][ ]?\Z",
    )
    hashes = re.compile(r"\b((?:encrypted-password|ssh-\w+)\s+)\S+")
    kept = "not needed: the commit stored it"

    async def prepare(self, session: CliSession, wait: float) -> None:
        if session.landed.endswith(("%", "#")):
            session.cli.send("cli")
            # The CLI's own prompt can name the user and host differently from the shell's.
            _, text = await session.cli.expect(self.style.first, timeout=wait)
            name = re.search(self.style.first, text, re.MULTILINE).group(1)
            session.prompt = self.style.later.replace("NAME", re.escape(name[:15]))
        await session.run("set cli screen-length 0", timeout=wait)

    async def apply(self, session: CliSession, step: Step) -> None:
        wait, root = step.wait, step.username == "root"
        node = "root-authentication" if root else f"login user {step.username}"
        found = await session.run(f"show configuration system {node} | display set", timeout=wait)
        if why := self.complaint(_ERROR, found):
            raise Refused(f"{session.login.username} may not read the configuration: {why}")
        if f"set system {node}" not in found:
            raise Refused(
                f"the device has no local user '{step.username}'; it is probably kept on a "
                "RADIUS or TACACS+ server, and must be changed there"
            )
        order = await session.run(
            "show configuration system authentication-order | display set", timeout=wait
        )
        first = re.search(r"set system authentication-order (\S+)", order)
        if first and first.group(1) != "password":
            raise Refused(
                f"logins are checked by a {first.group(1)} server first, so a new local "
                "password could not be verified"
            )
        text = await session.run("configure exclusive", timeout=wait)
        if why := self.complaint(_ERROR, text):
            # Someone else is configuring, or left changes that a commit would take along.
            raise Busy(f"the configuration could not be locked: {why}")
        path = f"system {node}" + ("" if root else " authentication")
        try:
            text = await self.ask(
                session,
                f"set {path} plain-text-password",
                [(r"^new password:\s*\Z", step.new), (r"retype new password:\s*\Z", step.new)],
                wait,
            )
            if why := self.complaint(_ERROR, text):
                raise Refused(why)
            step.sent = True
            text = await session.run("commit and-quit", timeout=max(wait, _COMMIT_SECONDS))
        except Refused:
            await self._leave(session, wait)
            raise
        if "commit complete" in text:
            return
        await self._leave(session, wait)
        if why := self.complaint(_ERROR, text):
            raise Refused(why)
        raise Unclear("the commit gave no clear answer")

    async def _leave(self, session: CliSession, wait: float) -> None:
        await self.quietly(session, "rollback 0", wait=wait)
        try:
            await self.ask(session, "exit configuration-mode", [(_LEAVE, "yes")], wait)
        except Exception:  # noqa: BLE001, S110 - the session is closed next anyway
            pass
