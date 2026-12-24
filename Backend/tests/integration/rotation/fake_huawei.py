"""A simulated Huawei VRP switch: the V200R023C00 command reference's prompts behind real SSH."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from tests.integration.rotation.fake_cli import FakeCli

UNKNOWN = "                  ^\nError: Unrecognized command found at '^' position.\n"
INCOMPLETE = "                  ^\nError: Incomplete command found at '^' position.\n"
RULES = "Please configure the login password (8-128)\n"


@dataclass
class FakeHuawei(FakeCli):
    platform = "huawei_vrp"
    level: int = 15
    # Older software: no change-password, and no prompts for the AAA command.
    prompts: bool = True
    # CloudEngine: changes wait for "commit".
    two_stage: bool = False
    # Answered instead of accepting the new password.
    refuses: str | None = None
    old_verified: bool = True
    offers_change: bool = False
    staged: dict[str, str] = field(default_factory=dict, repr=False)

    async def talk(self, user: str, write, read_line) -> None:
        view = ""
        write("\nInfo: The max number of VTY users is 5 <see the manual>\n")
        if self.offers_change:
            write("Warning: The password needs to be changed. Change now? [Y/N]: ")
            assert (await read_line()).lower() == "n"
        while True:
            mark = ("*" if self.staged else "~") if self.two_stage else ""
            write(f"[{mark}isb-dist-01{view}]" if view else "<isb-dist-01>")
            line = await read_line()
            answer = self.fault(line)
            if answer == "drop":
                return
            if answer is not None and answer != "drop-after":
                write(answer + "\n")
            elif line == "screen-length 0 temporary":
                write("Info: The configuration takes effect on the current user terminal only.\n")
            elif line == "system-view" and self.level >= 2:
                write("Enter system view, return user view with Ctrl+Z.\n")
                view = "-"
            elif line == "aaa" and view:
                view = "-aaa"
            elif line == "return":
                if self.staged:
                    write("Uncommitted configurations found. Commit? [Y(yes)/N(no)/C(cancel)]:")
                    assert (await read_line()) == "n"
                    self.staged = {}
                view = ""
            elif line == "commit" and self.two_stage:
                self.users.update(self.staged)
                self.staged = {}
            elif line.startswith("display current-configuration | include local-user "):
                name = line.split("local-user ")[1].strip()
                for u, p in self.users.items():
                    if u.startswith(name):
                        digest = hashlib.sha256(p.encode()).hexdigest()
                        write(f" local-user {u} password irreversible-cipher $1c${digest}\n")
                        write(f" local-user {u} service-type ssh\n")
                        level = 1 if u == "viewer" else 15
                        write(f" local-user {u} privilege level {level}\n")
            elif line == "save" and not view:
                write("The current configuration will be written to flash:/vrpcfg.zip.\n")
                write("Are you sure to continue?[Y/N]")
                if (await read_line()) == "y":
                    self.saved = dict(self.users)
                    write("Now saving the current configuration to the slot 0.\n")
                    write("Info: Save the configuration successfully.\n")
            elif line == "local-user change-password" and not view and self.prompts:
                write(RULES + "Plese enter old password: ")
                old = await read_line(echo=False)
                write("Please enter new password: ")
                new = await read_line(echo=False)
                write("Please confirm new password: ")
                again = await read_line(echo=False)
                if self.refuses or old != self.users[user] or new != again:
                    write(f"{self.refuses or 'Error: The old password is incorrect.'}\n")
                else:
                    self.users[user] = new
                    write("Info: The password is changed successfully.\n")
            elif line.startswith("local-user ") and view == "-aaa":
                await self._set_in_aaa(user, line.split(" "), write, read_line)
            else:
                write(UNKNOWN)
            if answer == "drop-after":
                return

    async def _set_in_aaa(self, user: str, words: list[str], write, read_line) -> None:
        name, new = words[1], ""
        if words[2:] == ["password"]:
            if not self.prompts:
                write(INCOMPLETE)
                return
            write(RULES)
            if name == user and self.old_verified:
                write("Please enter old password: ")
                await read_line(echo=False)
            write("Please enter password: ")
            new = await read_line(echo=False)
            write("Please confirm password: ")
            assert await read_line(echo=False) == new
        elif words[2:4] == ["password", "irreversible-cipher"]:
            new = words[4]
        write("Warning: The user using this account will be logged out. Continue? [Y/N]")
        if (await read_line()) != "y":
            return
        if self.refuses:
            write(self.refuses + "\n")
            return
        (self.staged if self.two_stage else self.users)[name] = new
