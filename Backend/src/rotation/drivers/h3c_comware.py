"""H3C Comware 7 over SSH (ROTATION.md section 2).

``local-user X class manage`` / ``password`` in the system view, typed at its prompts, for an
account's own change and for a reset through another administrator. Software without those
prompts gets ``password simple <new>``. The first command would CREATE a missing user, so the
user has to exist first. Persist: ``save force``. Verify: a fresh SSH login.
"""

from __future__ import annotations

import re

from src.core.enums import Platform
from src.rotation.drivers.network_cli import HUAWEI_STYLE, CliSession
from src.rotation.drivers.network_driver import NetworkDriver, Refused, Step

_ERROR = re.compile(r"^\s*(%(?!%)|error\b)|permission denied|failed", re.IGNORECASE | re.MULTILINE)
_SAVE_SECONDS = 120.0


class H3cComwareDriver(NetworkDriver):
    platform = Platform.H3C_COMWARE
    style = HUAWEI_STYLE
    prelude = ("screen-length disable",)
    hashes = re.compile(r"\b(hash\s+)\S+")

    async def apply(self, session: CliSession, step: Step) -> None:
        wait = step.wait
        found = await session.run(
            f"display local-user user-name {step.username} class manage", timeout=wait
        )
        if "ermission denied" in found:
            raise Refused(f"{session.login.username} may not manage users on this device")
        if not re.search(rf"management user {re.escape(step.username)}\b", found, re.IGNORECASE):
            raise Refused(
                f"the device has no local management user '{step.username}' (Comware 7); it may "
                "be kept on a RADIUS or HWTACACS server, and must be changed there"
            )
        try:
            for command in ("system-view", f"local-user {step.username} class manage"):
                text = await session.run(command, timeout=wait)
                if why := self.complaint(_ERROR, text):
                    raise Refused(f"{session.login.username} may not change users: {why}")
            text = await self.ask(
                session,
                "password",
                [
                    (r"^(?=[^\n]*old)[^\n]*password\s*:\s*\Z", step.current),
                    (r"^(?![^\n]*(old|confirm))[^\n]*password\s*:\s*\Z", step.new),
                    (r"^\s*confirm[^\n]*:\s*\Z", step.new),
                ],
                wait,
                step,
            )
            if not step.sent and "assword" not in text:
                step.sent = True
                text = await session.run(f"password simple {step.new}", timeout=wait)
            if why := self.complaint(_ERROR, text):
                raise Refused(why)
        finally:
            await self.quietly(session, "return", wait=wait)

    async def save(self, session: CliSession, wait: float) -> str:
        text = await session.run("save force", timeout=max(wait, _SAVE_SECONDS))
        if "successfully" not in text:
            raise Refused("the device did not save its configuration")
        return "configuration saved"
