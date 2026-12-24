"""A simulated Cisco IOS router: an IOS-like CLI behind real SSH."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from tests.integration.rotation.fake_cli import FakeCli

INVALID = "               ^\n% Invalid input detected at '^' marker.\n"


@dataclass
class FakeCisco(FakeCli):
    platform = "cisco_ios"
    privilege: int = 15
    enable: str | None = field(default=None, repr=False)
    scrypt: bool = True
    # Users kept as "username X password ...".
    old_style: set[str] = field(default_factory=set)
    config: list[str] = field(default_factory=lambda: ["line vty 0 4"])
    banner: str = "*** Authorized access only #\n"

    def hash_of(self, user: str) -> str:
        return "$9$" + hashlib.sha256(self.users[user].encode()).hexdigest()

    async def talk(self, user: str, write, read_line) -> None:
        privileged, mode = self.privilege == 15, ""
        write(self.banner)
        while True:
            write(f"isb-core-01{mode}{'#' if privileged else '>'}")
            line = await read_line()
            answer = self.fault(line)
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

    def _running(self) -> list[str]:
        users = [
            f"username {u} privilege {1 if u == 'viewer' else self.privilege} "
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
