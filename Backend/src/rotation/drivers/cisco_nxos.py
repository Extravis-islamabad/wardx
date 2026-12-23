"""Cisco NX-OS over SSH (ROTATION.md section 2).

- Change (self): ``change-password``, which asks for the old and new passwords, so neither is
  part of a command. Older software lacks it and gets the reconcile command.
- Reconcile: ``username X password <new>`` in configuration mode. It would CREATE a missing
  user, so the user has to exist first, and not only on a TACACS+ or RADIUS server.
- Persist: ``copy running-config startup-config``. Verify: a fresh SSH login.
"""

from __future__ import annotations

import re

from src.core.enums import Platform
from src.rotation.drivers.network_cli import CISCO_STYLE, CliSession
from src.rotation.drivers.network_driver import Busy, NetworkDriver, Refused, Step, Unclear

_UNKNOWN = re.compile(r"% ?(Invalid (command|input)|Incomplete command)", re.IGNORECASE)
_REFUSED = re.compile(
    r"% ?(Invalid|Incomplete|Ambiguous|Permission denied)|password is weak|bad password"
    r"|password strength|incorrect|mismatch|do(es)? not match|not allowed|failed|failure",
    re.IGNORECASE,
)
# Any other complaint, except syslog lines (%AAA-6-...).
_COMPLAINT = re.compile(r"^\s*(%(?! ?[A-Z0-9_]+-\d-)|ERROR\b)", re.MULTILINE)
_REMOTE_FIRST = re.compile(r"^\s*default:\s*group\b", re.MULTILINE)
_SAVE_SECONDS = 180.0


class CiscoNxosDriver(NetworkDriver):
    platform = Platform.CISCO_NXOS
    style = CISCO_STYLE
    prelude = ("terminal length 0",)
    hashes = re.compile(r"\b(password\s+\d\s+)\S+")

    async def apply(self, session: CliSession, step: Step) -> None:
        wait = step.wait
        if step.current is not None:
            text = await self.ask(
                session,
                "change-password",
                [
                    (r"old password:\s*\Z", step.current),
                    (r"enter new password:\s*\Z", step.new),
                    (r"confirm new password:\s*\Z", step.new),
                ],
                wait,
                step,
            )
            if step.sent or not _UNKNOWN.search(text):
                self._judge(text)
                return
        found = await session.run(f"show user-account {step.username}", timeout=wait)
        if _UNKNOWN.search(found) or "Permission denied" in found:
            raise Refused(
                f"{session.login.username} may not manage users (network-admin is needed)"
            )
        if not re.search(rf"^\s*user:\s*{re.escape(step.username)}\s*$", found, re.MULTILINE):
            raise Refused(
                f"the device has no local user '{step.username}'; it is probably kept on a "
                "TACACS+ or RADIUS server, and must be changed there"
            )
        if "REMOTE authentication" in found:
            raise Refused(f"'{step.username}' signs in through a TACACS+ or RADIUS server")
        if _REMOTE_FIRST.search(await session.run("show aaa authentication", timeout=wait)):
            raise Refused(
                "logins are checked by an AAA server first, so a new local password could not "
                "be verified"
            )
        text = await session.run("configure terminal", timeout=wait)
        if "(config" not in text.splitlines()[-1]:
            raise Busy(f"no configuration mode: {self.complaint(_REFUSED, text) or 'no answer'}")
        step.sent = True
        text = await session.run(f"username {step.username} password {step.new}", timeout=wait)
        await self.quietly(session, "end", wait=wait)
        self._judge(text)

    def _judge(self, text: str) -> None:
        if why := self.complaint(_REFUSED, text):
            raise Refused(why)
        if why := self.complaint(_COMPLAINT, text):
            raise Unclear(why)

    async def save(self, session: CliSession, wait: float) -> str:
        text = await session.run(
            "copy running-config startup-config", timeout=max(wait, _SAVE_SECONDS)
        )
        done = re.search(r"copy complete|100%", text, re.IGNORECASE)
        if not done or re.search(r"abort|failed|denied", text, re.IGNORECASE):
            raise Refused("the device did not save its configuration")
        return "saved to startup-config"
