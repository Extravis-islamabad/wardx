"""An SSH server that takes the keys in its users' real authorized_keys files, and runs what it is
sent in a real ``sh`` with that user's home folder."""

from __future__ import annotations

import asyncio
import os
import pathlib
import re
import shutil

import asyncssh

SUDO = re.compile(r"^sudo -n -u (\S+) -H (.*)$", re.DOTALL)
SH = shutil.which("sh")


class KeyServer:
    def __init__(self, root: pathlib.Path) -> None:
        self.root = root
        self.sudoers: set[str] = set()
        # Keys are read from here instead, as with a central key service.
        self.elsewhere: dict[str, str] = {}
        # Keys of these kinds are not accepted, as an old server's.
        self.refused_kinds: set[str] = set()
        self.unwritable = False
        self.commands: list[str] = []
        self.logins: list[tuple[str, bool]] = []
        self.port = 0
        self._server: asyncssh.SSHAcceptor | None = None

    def home(self, user: str) -> pathlib.Path:
        return self.root / user

    def file(self, user: str) -> pathlib.Path:
        return self.home(user) / ".ssh" / "authorized_keys"

    def allow(self, user: str, *lines: str) -> None:
        self.file(user).parent.mkdir(parents=True, exist_ok=True)
        self.file(user).write_bytes("".join(f"{ln}\n" for ln in lines).encode())

    def lines(self, user: str) -> list[str]:
        return self.file(user).read_text().splitlines()

    def accepts(self, user: str, key: asyncssh.SSHKey) -> bool:
        if key.get_algorithm() in self.refused_kinds:
            return False
        blob = key.export_public_key("openssh").decode().split()[1]
        listed = self.elsewhere.get(user)
        if listed is None:
            listed = self.file(user).read_text() if self.file(user).exists() else ""
        return any(blob in line.split() for line in listed.splitlines())

    async def start(self) -> None:
        owner = self

        class Server(asyncssh.SSHServer):
            def begin_auth(self, username: str) -> bool:
                return True

            def public_key_auth_supported(self) -> bool:
                return True

            def validate_public_key(self, username: str, key: asyncssh.SSHKey) -> bool:
                good = owner.accepts(username, key)
                owner.logins.append((username, good))
                return good

        self.host_key = asyncssh.generate_private_key("ssh-ed25519")
        self._server = await asyncssh.listen(
            "127.0.0.1",
            0,
            server_factory=Server,
            server_host_keys=[self.host_key],
            process_factory=self._run,
            encoding=None,
        )
        self.port = self._server.get_port()

    async def stop(self) -> None:
        self._server.close()
        await self._server.wait_closed()

    async def _run(self, process: asyncssh.SSHServerProcess) -> None:
        command = process.command or ""
        self.commands.append(command)
        user = process.get_extra_info("username")
        sudo = SUDO.match(command)
        stdin = await process.stdin.read()
        if sudo and user not in self.sudoers:
            process.stderr.write(b"sudo: a password is required\n")
            process.exit(1)
            return
        if sudo:
            user, command = sudo.groups()
        if self.unwritable and "umask" in command:
            process.exit(4)
            return
        child = await asyncio.create_subprocess_exec(
            SH,
            "-c",
            command,
            env={**os.environ, "HOME": self.home(user).as_posix()},
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        out, err = await child.communicate(stdin)
        process.stdout.write(out)
        process.stderr.write(err)
        process.exit(child.returncode)
