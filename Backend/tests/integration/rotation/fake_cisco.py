"""A simulated Cisco IOS router on 127.0.0.1: real SSH in front of an IOS-like CLI."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

import asyncssh

INVALID = "               ^\n% Invalid input detected at '^' marker.\n"


@dataclass
class FakeCisco:
    # The running configuration's users, and what a reload would bring back.
    users: dict[str, str] = field(repr=False)
    privilege: int = 15
    enable: str | None = field(default=None, repr=False)
    scrypt: bool = True
    # Users kept as "username X password ...".
    old_style: set[str] = field(default_factory=set)
    config: list[str] = field(default_factory=lambda: ["line vty 0 4"])
    # Answers given once instead of the normal one, by the start of the command.
    # "drop" closes the connection; "drop-after" does so once the command took effect.
    faults: dict[str, list[str]] = field(default_factory=dict)
    banner: str = "*** Authorized access only #\n"
    typed: list[str] = field(default_factory=list, repr=False)
    logins: list[tuple[str, bool]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.saved = dict(self.users)
        self.key = asyncssh.generate_private_key("ssh-rsa")

    @property
    def port(self) -> int:
        return self.server.get_port()

    async def start(self) -> FakeCisco:
        device = self

        class Server(asyncssh.SSHServer):
            def begin_auth(self, username: str) -> bool:
                return True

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

    def hash_of(self, user: str) -> str:
        return "$9$" + hashlib.sha256(self.users[user].encode()).hexdigest()

    def reload(self) -> None:
        self.users = dict(self.saved)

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
                if data in (b"\r", b"\n"):
                    write("\n")
                    self.typed.append(line)
                    return line
                line += data.decode()
                if echo:
                    write(data.decode())

        privileged, mode = self.privilege == 15, ""
        write(self.banner)
        try:
            while True:
                write(f"isb-core-01{mode}{'#' if privileged else '>'}")
                line = await read_line()
                fault = next((k for k, v in self.faults.items() if v and line.startswith(k)), None)
                answer = self.faults[fault].pop(0) if fault else None
                if answer == "drop":
                    break
                if answer is not None and answer != "drop-after":
                    if line.startswith("copy"):
                        write("Destination filename [startup-config]? ")
                        await read_line()
                    write(answer + "\n")
                elif line == "enable":
                    for _ in range(3):
                        write("Password: ")
                        if await read_line(echo=False) == self.enable:
                            privileged = True
                            break
                    else:
                        write("% Bad secrets\n\n")
                elif line == "terminal length 0":
                    pass
                elif not privileged:
                    write(INVALID)
                elif line == "configure terminal":
                    write("Enter configuration commands, one per line.  End with CNTL/Z.\n")
                    mode = "(config)"
                elif line == "end":
                    mode = ""
                elif line.startswith("show running-config | include "):
                    wanted = re.compile(line.split("include ", 1)[1])
                    write("".join(f"{x}\n" for x in self._running() if wanted.search(x)))
                elif line == "copy running-config startup-config":
                    write("Destination filename [startup-config]? ")
                    await read_line()
                    self.saved = dict(self.users)
                    write("Building configuration...\n[OK]\n")
                elif mode and line.startswith("username "):
                    write(self._set_user(line))
                else:
                    write(INVALID)
                if answer == "drop-after":
                    break
        except (EOFError, asyncssh.Error):
            pass
        process.exit(0)

    def _running(self) -> list[str]:
        users = [
            f"username {u} privilege {self.privilege} "
            + ("password 7 0822455D0A16" if u in self.old_style else f"secret 9 {self.hash_of(u)}")
            for u in self.users
        ]
        return ["hostname isb-core-01", *users, *self.config]

    def _set_user(self, line: str) -> str:
        words = line.split(" ")
        if words[2:4] == ["algorithm-type", "scrypt"]:
            if not self.scrypt:
                return INVALID
            del words[2:4]
        if len(words) != 4 or words[2] != "secret":
            return INVALID
        self.users[words[1]] = words[3]
        return ""
