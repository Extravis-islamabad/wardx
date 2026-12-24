"""SSH keys of Linux and Unix accounts (docs/phase1/SSH_KEY_ROTATION.md).

- Change: the new public key goes next to the old one in ``~/.ssh/authorized_keys``, so a new key
  the server does not take locks nobody out.
- ``take_off``: once a login with the new key worked, the old one is removed.
- Through a reconcile account the same is done as the account itself, with ``sudo -n -u``. Never
  as root: a home folder belongs to its user, who could point the file elsewhere.

Only public keys reach the server. The file is written beside the old one and moved into place,
and only if nobody changed it since PAMX read it.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable

import asyncssh

from src.rotation.drivers.base import (
    AccountRef,
    Capability,
    DriverContext,
    Outcome,
    StepResult,
)
from src.rotation.drivers.linux import _USERNAME, LinuxDriver, LinuxSession
from src.rotation.ssh_keys import holds, public_part, with_key, without_key

# One line and no single quotes: they pass through the user's own shell, whatever that is.
READ = (
    'f="$HOME/.ssh/authorized_keys"; if test -h "$f"; then exit 7; fi; '
    'if test -e "$f"; then cksum < "$f" && cat "$f"; else echo none; fi'
)
WRITE = (
    'umask 077; d="$HOME/.ssh"; f="$d/authorized_keys"; t="$d/.pamx.$$"; mkdir -p "$d" || exit 3; '
    'if test -e "$f"; then test "$(cksum < "$f")" = "$1" || exit 9; cp -p "$f" "$t" || exit 3; '
    'else test "$1" = none || exit 9; fi; '
    # Not left to cp: a file others may write to is refused by sshd.
    'cat > "$t" && chmod 600 "$t" && test "$(wc -c < "$t")" -eq "$2" && mv -f "$t" "$f" && exit 0; '
    'rm -f "$t"; exit 4'
)
_SUM = re.compile(rb"^(none|\d+ \d+)$")
_MAX_FILE = 1_000_000
_WHY = {
    3: "~/.ssh cannot be written",
    4: "authorized_keys cannot be written",
    7: "authorized_keys is a link; PAMX changes only a file of the account's own",
    9: "authorized_keys was changed by someone else at the same moment",
}


class _Stopped(Exception):
    def __init__(self, result: StepResult) -> None:
        super().__init__(result.detail)
        self.result = result


class LinuxKeyDriver(LinuxDriver):
    capabilities = LinuxDriver.capabilities | {Capability.SSH_KEY}

    async def change(
        self,
        session: LinuxSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        try:
            old = public_part(current)[1] if current else None
        except ValueError as exc:
            return StepResult(Outcome.REFUSED, str(exc))

        def edit(content: bytes) -> bytes:
            if old and not holds(content, old):
                raise _Stopped(
                    StepResult(
                        Outcome.REJECTED_BY_DEVICE,
                        "the current key is not in ~/.ssh/authorized_keys, so this server gets "
                        "its keys from elsewhere",
                    )
                )
            return with_key(content, public_part(new), old)

        return await self._edit(session, account, edit, "the new key was added", ctx)

    async def reconcile(
        self, session: LinuxSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        try:
            old = public_part(ctx.old_key)[1] if ctx.old_key else None
        except ValueError:
            old = None

        def edit(content: bytes) -> bytes:
            return with_key(content, public_part(new), old)

        return await self._edit(session, account, edit, "the new key was added", ctx)

    async def take_off(
        self,
        session: LinuxSession,
        account: AccountRef,
        gone: str,
        keep: str | None,
        ctx: DriverContext,
    ) -> StepResult:
        """Remove one key; with ``keep``, only while that other one is there."""
        try:
            blob = public_part(gone)[1]
        except ValueError as exc:
            return StepResult(Outcome.OK, f"look at authorized_keys by hand: {exc}")
        kept = public_part(keep)[1] if keep else None

        def edit(content: bytes) -> bytes:
            if kept and not holds(content, kept):
                raise _Stopped(
                    StepResult(Outcome.REJECTED_BY_DEVICE, "the new key is no longer in the file")
                )
            return without_key(content, blob)

        return await self._edit(session, account, edit, "the key was removed", ctx)

    async def _edit(
        self,
        session: LinuxSession,
        account: AccountRef,
        edit: Callable[[bytes], bytes],
        done: str,
        ctx: DriverContext,
    ) -> StepResult:
        if not _USERNAME.match(account.username):
            return StepResult(Outcome.REJECTED_BY_DEVICE, "unsupported user name")
        writing = False
        try:
            status, out, err = await self._run(session, account, READ, "", b"", ctx)
            first, _, content = out.partition(b"\n")
            first = b" ".join(first.split())
            if status or not _SUM.match(first):
                return self._refused(session, account, status, err, ctx)
            if len(content) > _MAX_FILE:
                return StepResult(Outcome.REJECTED_BY_DEVICE, "authorized_keys is too big")
            changed = edit(content)
            if changed != content:
                writing = True
                args = f"'{first.decode()}' {len(changed)}"
                status, _, err = await self._run(session, account, WRITE, args, changed, ctx)
                if status:
                    return self._refused(session, account, status, err, ctx)
        except _Stopped as exc:
            return exc.result
        except (TimeoutError, OSError, asyncssh.Error) as exc:
            detail = f"The connection broke off: {exc or 'no answer'}"
            return StepResult(
                Outcome.AMBIGUOUS if writing else Outcome.UNREACHABLE,
                detail,
                ctx.transcript.take(),
            )
        ctx.transcript.write(f"[{done}]\n")
        return StepResult(Outcome.OK, done, ctx.transcript.take())

    @staticmethod
    async def _run(
        session: LinuxSession,
        account: AccountRef,
        script: str,
        args: str,
        stdin: bytes,
        ctx: DriverContext,
    ) -> tuple[int, bytes, bytes]:
        command = f"sh -c '{script}' pamx {args}".rstrip()
        if session.login.username != account.username:
            command = f"sudo -n -u {account.username} -H {command}"
        what = "read" if script is READ else "write"
        ctx.transcript.write(f"[{what} ~{account.username}/.ssh/authorized_keys]\n")
        # Without anything to send the end has to be said, or ``cat`` would wait for more.
        given = {"input": stdin} if stdin else {"stdin": asyncssh.DEVNULL}
        done = await asyncio.wait_for(
            session.conn.run(command, encoding=None, **given), ctx.command_timeout
        )
        status = done.exit_status if done.exit_status is not None else -1
        return status, done.stdout or b"", done.stderr or b""

    @staticmethod
    def _refused(
        session: LinuxSession, account: AccountRef, status: int, err: bytes, ctx: DriverContext
    ) -> StepResult:
        said = err.decode(errors="replace")[-500:].strip()
        ctx.transcript.write(said + "\n")
        detail = _WHY.get(status)
        if session.login.username != account.username and "sudo" in said:
            detail = f"the reconcile account may not run sh as {account.username} through sudo"
        return StepResult(
            Outcome.REJECTED_BY_DEVICE,
            detail or f"the server did not let PAMX at authorized_keys (exit {status})",
            ctx.transcript.take(),
        )
