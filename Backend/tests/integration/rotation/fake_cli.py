"""What the simulated network devices share: a real SSH server on 127.0.0.1 and typed lines."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

import asyncssh


@dataclass
class FakeCli:
    # The running configuration's users, and what a reload would bring back.
    users: dict[str, str] = field(repr=False)
    # Answers given once instead of the normal one, by the start of the command.
    # "drop" closes the connection; "drop-after" does so once the command took effect.
    faults: dict[str, list[str]] = field(default_factory=dict)
    typed: list[str] = field(default_factory=list, repr=False)
    refuses_kbdint: ClassVar[bool] = False
    logins: list[tuple[str, bool]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.saved = dict(self.users)
        self.key = asyncssh.generate_private_key("ssh-rsa")

    @property
    def port(self) -> int:
        return self.server.get_port()

    async def start(self) -> FakeCli:
        device = self

        class Server(asyncssh.SSHServer):
            def begin_auth(self, username: str) -> bool:
                return True

            def kbdint_auth_supported(self) -> bool:
                return device.refuses_kbdint

            def get_kbdint_challenge(self, username, lang, submethods) -> bool:
                return False  # refused without a question, as Windows does

            def password_auth_supported(self) -> bool:
                return True

            def validate_password(self, username: str, password: str) -> bool:
                ok = device.users.get(username) == password
                device.logins.append((username, ok))
                return ok

        self.server = await asyncssh.create_server(
            Server,
            "127.0.0.1",
            0,
            server_host_keys=[self.key],
            process_factory=self._session,
            encoding=None,
            line_editor=False,
        )
        return self

    async def stop(self) -> None:
        self.server.close()
        await self.server.wait_closed()

    def reload(self) -> None:
        self.users = dict(self.saved)

    def fault(self, line: str) -> str | None:
        key = next((k for k, v in self.faults.items() if v and line.startswith(k)), None)
        return self.faults[key].pop(0) if key else None

    async def _session(self, process: asyncssh.SSHServerProcess) -> None:
        def write(text: str) -> None:
            process.stdout.write(text.replace("\n", "\r\n").encode())

        async def read_line(echo: bool = True) -> str:
            line = ""
            while True:
                try:
                    data = await process.stdin.read(1)
                except asyncssh.TerminalSizeChanged:
                    continue
                if not data:
                    raise EOFError
                if data in (b"\r", b"\n", b"\x03"):
                    write("\n")
                    self.typed.append(line)
                    return "\x03" if data == b"\x03" else line
                line += data.decode()
                if echo:
                    write(data.decode())

        async def press() -> str:
            """One key, as a pager waits for."""
            return (await process.stdin.read(1)).decode()

        self.press = press
        try:
            await self.talk(process.get_extra_info("username"), write, read_line)
        except (EOFError, asyncssh.Error):
            pass
        process.exit(0)

    async def talk(self, user: str, write, read_line) -> None:
        raise NotImplementedError
