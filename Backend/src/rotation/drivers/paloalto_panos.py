"""Palo Alto PAN-OS over SSH (ROTATION.md section 2).

- Change (self): ``set password`` in operational mode, which asks for the old and new ones.
- Reconcile: ``set mgt-config users X password`` in configuration mode, typed at its prompts.
  It would CREATE a missing administrator, so the account has to exist first.
- A new password works at once, but only a commit keeps it over a restart. Persist commits the
  changes of PAMX's own login and nobody else's (``commit partial admin <login>``).
"""

from __future__ import annotations

import re

from src.core.enums import Platform
from src.rotation.drivers.network_cli import CliSession, PromptStyle
from src.rotation.drivers.network_driver import NetworkDriver, Refused, Step, Unclear

_ERROR = re.compile(
    r"invalid syntax|unknown command|server error|^\s*error|incorrect|do(es)?n.t match|do not match"
    r"|not allowed|failed|not authorized|must (contain|be|have|differ)|too short|minimum",
    re.IGNORECASE | re.MULTILINE,
)
_COMMIT_SECONDS = 600.0


class PaloaltoPanosDriver(NetworkDriver):
    platform = Platform.PALOALTO_PANOS
    # admin@PA-1> and admin@PA-1#, with the state in brackets on firewalls in a pair.
    style = PromptStyle(
        r"^([\w.\-]+@[\w.\-]+)(?:\([^)\n]*\))?>[ ]?\Z",
        r"^NAME[^\s>#(]*(?:\([^)\n]*\))?[>#][ ]?\Z",
    )
    prelude = ("set cli pager off",)
    hashes = re.compile(r"\b(phash\s+)\S+")

    async def apply(self, session: CliSession, step: Step) -> None:
        if step.current is not None:
            command = "set password"
            questions = [(r"old password\s*:\s*\Z", step.current)]
        else:
            await self._require_user(session, step)
            command, questions = f"set mgt-config users {step.username} password", []
        questions += [
            (r"enter (new )?password\s*:\s*\Z", step.new),
            (r"confirm (new )?password\s*:\s*\Z", step.new),
        ]
        try:
            text = await self.ask(session, command, questions, step.wait, step)
            if why := self.complaint(_ERROR, text):
                raise Refused(why)
            if not step.sent:
                raise Unclear("the device did not ask for the new password")
        finally:
            if step.current is None:
                await self.quietly(session, "exit", wait=step.wait)

    async def _require_user(self, session: CliSession, step: Step) -> None:
        text = await session.run("configure", timeout=step.wait)
        if not text.rstrip().endswith("#"):
            raise Refused(f"{session.login.username} may not configure this device")
        found = await session.run(f"show mgt-config users {step.username}", timeout=step.wait)
        known = re.search(rf"(^|\s){re.escape(step.username)}\s*\{{|phash|permissions", found)
        why = ""
        if _ERROR.search(found) or not known:
            why = f"the device has no local administrator '{step.username}'"
        elif re.search(r"authentication-profile\s+\S", found):
            why = f"'{step.username}' signs in through a remote server, and must be changed there"
        if why:
            await self.quietly(session, "exit", wait=step.wait)
            raise Refused(why)

    async def save(self, session: CliSession, wait: float) -> str:
        text = await session.run("configure", timeout=wait)
        if not text.rstrip().endswith("#"):
            raise Refused(f"{session.login.username} may not commit, so a restart would undo it")
        text = await session.run(
            f"commit partial admin {session.login.username}", timeout=max(wait, _COMMIT_SECONDS)
        )
        await self.quietly(session, "exit", wait=wait)
        if re.search(r"committed successfully|no changes to commit", text, re.IGNORECASE):
            return "committed"
        raise Refused(f"the commit failed: {self.complaint(_ERROR, text) or 'no clear answer'}")
