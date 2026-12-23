"""An interactive CLI session on a network device, shared by the drivers that use one.

The device's own prompt is learned right after the login and every later answer is read up
to that prompt, so a banner or a password that happens to end in ``#`` is never taken for it.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass

import asyncssh

from src.rotation.cli import Cli, CliError
from src.rotation.drivers.base import (
    Credential,
    DriverContext,
    DriverError,
    Outcome,
    StepResult,
    TargetRef,
)
from src.rotation.drivers.ssh_login import ssh_login

# Devices cut long host names in their configuration prompt.
_NAME_KEPT = 15
YES_NO = r"\[Y/N\]\s*:?\s*\Z"
_UNPRINTABLE = re.compile(r"[^\x21-\x7e]")


def typeable(value: str) -> bool:
    """Whether a password can be typed on a command line as it is: visible ASCII, and no
    ``?``, which asks these devices for help instead of being entered."""
    return bool(value) and "?" not in value and not _UNPRINTABLE.search(value)


def first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")[:200]


def reason(exc: CliError) -> str:
    """The error without the device output it quotes, which may hold part of a hash."""
    return str(exc).split("; last output")[0]


@dataclass(frozen=True)
class PromptStyle:
    # The first prompt after the login; group 1 is the host name.
    first: str
    # Any later prompt, in every mode; NAME stands for the (start of the) host name.
    later: str


CISCO_STYLE = PromptStyle(r"^([A-Za-z0-9][\w.\-/:]*)[>#][ ]?\Z", r"^NAME[^\s>#]*[>#][ ]?\Z")
# <name> in the user view, [name-view] when configuring; CloudEngine puts ~ or * in front
# of the name, and firewalls in a pair put HRP_M or HRP_S in front of the bracket.
HUAWEI_STYLE = PromptStyle(
    r"^(?:HRP_[MS])?<([^<>\s]+)>[ ]?\Z",
    r"^(?:HRP_[MS])?(?:<NAME[^<>\s]*>|\[[~*]?NAME[^\]\s]*\])[ ]?\Z",
)


@dataclass
class CliSession:
    login: Credential
    conn: asyncssh.SSHClientConnection
    cli: Cli
    # Matches this device's prompt in any mode, and nothing else, at the end.
    prompt: str
    # The prompt the login landed on.
    landed: str

    async def run(self, command: str, *, timeout: float) -> str:  # noqa: ASYNC109
        """Type a command and return its output, without the echoed command."""
        self.cli.send(command)
        _, text = await self.cli.expect(self.prompt, timeout=timeout)
        return text.partition("\n")[2]

    async def close(self) -> None:
        self.cli.close()
        self.conn.close()
        try:
            await asyncio.wait_for(self.conn.wait_closed(), 5)
        except (TimeoutError, OSError, asyncssh.Error):
            pass


async def open_cli(
    target: TargetRef, login: Credential, ctx: DriverContext, style: PromptStyle
) -> CliSession:
    """Log in once (pinned host key) and wait for the device's prompt, or raise DriverError.
    An offer to change the password first ([Y/N]) is declined."""
    ctx.transcript.add_secret(login.secret)
    conn = await ssh_login(target, login.username, login.secret, timeout=ctx.connect_timeout)
    ctx.transcript.write(f"[connected to {target.name} as {login.username}]\n")
    try:
        cli = await asyncio.wait_for(
            Cli.open(conn, [login.secret, login.enable_secret or ""]), ctx.connect_timeout
        )
        which, text = await cli.expect(style.first, YES_NO, timeout=ctx.command_timeout)
        if which == 1:
            cli.send("n")
            _, text = await cli.expect(style.first, timeout=ctx.command_timeout)
    except (CliError, OSError, TimeoutError, asyncssh.Error) as exc:
        conn.close()
        detail = reason(exc) if isinstance(exc, CliError) else type(exc).__name__
        raise DriverError(
            StepResult(Outcome.UNREACHABLE, f"{target.name} gave no usable prompt: {detail}")
        ) from exc
    match = re.search(style.first, text, re.MULTILINE)
    name = re.escape(match.group(1)[:_NAME_KEPT])
    return CliSession(login, conn, cli, style.later.replace("NAME", name), match.group(0).strip())
