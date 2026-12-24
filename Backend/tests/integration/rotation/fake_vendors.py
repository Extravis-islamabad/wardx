"""Simulated network devices of five vendors behind real SSH: the dialogues that their
documentation shows. None of this proves a real device behaves the same."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from tests.integration.rotation.fake_cli import FakeCli


def digest(password: str) -> str:
    return "$9$" + hashlib.sha256(password.encode()).hexdigest()


@dataclass
class FakeVendor(FakeCli):
    # The login may manage users; and what the device says instead of taking a password.
    admin: bool = True
    refuses: str | None = None
    # Users that sign in through a RADIUS or TACACS+ server.
    remote: set[str] = field(default_factory=set)
    remote_first: bool = False
    mode: str = ""

    async def talk(self, user: str, write, read_line) -> None:
        self.mode = ""
        self.user, self.write, self.read = user, write, read_line
        write("*** Authorized access only # >\n")
        while True:
            write(self.prompt())
            line = await read_line()
            answer = self.fault(line)
            if answer == "drop":
                return
            if answer is not None and answer != "drop-after":
                write(answer + "\n")
                continue
            await self.do(line)
            if answer == "drop-after":
                return

    async def secret(self, question: str) -> str:
        self.write(question)
        return await self.read(False)

    def prompt(self) -> str:
        raise NotImplementedError

    async def do(self, line: str) -> None:
        raise NotImplementedError


@dataclass
class FakeNxos(FakeVendor):
    platform = "cisco_nxos"
    asks: bool = True  # knows change-password

    def prompt(self) -> str:
        return f"isb-nx-01{self.mode}# "

    async def do(self, line: str) -> None:
        if line == "terminal length 0":
            return
        if line == "change-password" and self.asks:
            old = await self.secret("Enter old password: ")
            new = await self.secret("Enter new password: ")
            again = await self.secret("Confirm new password: ")
            if self.refuses:
                self.write(self.refuses + "\n")
            elif old != self.users[self.user] or new != again:
                self.write("Incorrect old password\n")
            else:
                self.users[self.user] = new
        elif not self.admin:
            self.write("% Permission denied for the role\n")
        elif line.startswith("show user-account "):
            name = line.split()[-1]
            if name in self.users:
                self.write(f"user:{name}\n        this user account has no expiry date\n")
                self.write("        roles:network-admin\n")
                if name in self.remote:
                    self.write("account created through REMOTE authentication\n")
        elif line == "show user-account":
            for name in self.users:
                role = "network-operator" if name == "viewer" else "network-admin"
                self.write(f"user:{name}\n        this user account has no expiry date\n")
                self.write(f"        roles:{role}\n")
        elif line == "show aaa authentication":
            how = "group tacacs-isb" if self.remote_first else "local"
            self.write(f"         default: {how}\n         console: local\n")
        elif line == "configure terminal":
            self.write("Enter configuration commands, one per line. End with CNTL/Z.\n")
            self.mode = "(config)"
        elif line == "end":
            self.mode = ""
        elif self.mode and (m := re.fullmatch(r"username (\S+) password (\S+)", line)):
            if self.refuses:
                self.write(self.refuses + "\n")
            else:
                self.users[m[1]] = m[2]
        elif line == "copy running-config startup-config":
            self.saved = dict(self.users)
            self.write("[########################################] 100%\nCopy complete.\n")
        else:
            self.write("% Invalid command at '^' marker.\n")


@dataclass
class FakeJunos(FakeVendor):
    platform = "juniper_junos"
    shell: bool = False
    locked: bool = False
    staged: dict[str, str] = field(default_factory=dict, repr=False)

    def prompt(self) -> str:
        if self.shell:
            return f"{self.user}@isb-mx-01:~ # "
        return f"{{master:0}}{self.mode}\n{self.user}@isb-mx-01{'#' if self.mode else '>'} "

    async def do(self, line: str) -> None:
        show = "show configuration system "
        if line == "cli" and self.shell:
            self.shell = False
        elif line == "set cli screen-length 0":
            self.write("Screen length set to 0\n")
        elif not self.admin and line.startswith(show):
            self.write("error: permission denied for access to: system login\n")
        elif line == f"{show}authentication-order | display set":
            if self.remote_first:
                self.write("set system authentication-order radius\n")
                self.write("set system authentication-order password\n")
        elif m := re.fullmatch(rf"{show}login user (\S+) \| display set", line):
            if m[1] in self.users:
                self.write(f"set system login user {m[1]} class super-user\n")
                kept = f'encrypted-password "{digest(self.users[m[1]])}"'
                self.write(f"set system login user {m[1]} authentication {kept}\n")
        elif line == f"{show}login | display set":
            for name, secret in self.users.items():
                role = "read-only" if name == "viewer" else "super-user"
                self.write(f"set system login user {name} class {role}\n")
                kept = f'encrypted-password "{digest(secret)}"'
                self.write(f"set system login user {name} authentication {kept}\n")
        elif line == f"{show}root-authentication | display set":
            self.write('set system root-authentication encrypted-password "$9$x"\n')
        elif line == "configure exclusive":
            if self.locked:
                self.write("error: configuration database locked by:\n  ali terminal p0\n")
            else:
                self.write("warning: uncommitted changes will be discarded on exit\n")
                self.write("Entering configuration mode\n")
                self.mode = "[edit]"
        elif line.endswith("plain-text-password") and self.mode:
            name = "root" if "root-authentication" in line else line.split()[4]
            new = await self.secret("New password:")
            if self.refuses:
                self.write(self.refuses + "\n")
                return
            if await self.secret("Retype new password:") == new:
                self.staged[name] = new
        elif line == "commit and-quit":
            self.users.update(self.staged)
            self.saved = dict(self.users)
            self.staged, self.mode = {}, ""
            self.write(
                "configuration check succeeds\ncommit complete\nExiting configuration mode\n"
            )
        elif line == "rollback 0":
            self.staged = {}
            self.write("load complete\n")
        elif line == "exit configuration-mode" and self.mode:
            if self.staged:
                self.write("The configuration has been changed but not committed\n")
                self.write("Exit with uncommitted changes? [yes,no] (yes) ")
                await self.read()
            self.mode = ""
            self.write("Exiting configuration mode\n")
        else:
            self.write("unknown command.\n")


@dataclass
class FakeFortios(FakeVendor):
    platform = "fortinet_fortios"
    # 7.0: nothing more; 7.2: the old password in the command; 7.6: a prompt.
    asks: str = "7.0"
    vdoms: bool = False
    editing: str = ""
    staged: str = ""

    def prompt(self) -> str:
        return f"ISB-FGT-01{f' ({self.mode})' if self.mode else ''} # "

    async def do(self, line: str) -> None:
        words = line.split(" ")
        above = "global" if self.vdoms else ""
        if line == "":
            return
        if line == "config global" and self.vdoms and not self.mode:
            self.mode = "global"
        elif line == "config system admin" and self.mode == above and self.admin:
            self.mode = "admin"
        elif line == "show system admin" and self.mode == above and self.admin:
            self.write("config system admin\n")
            for name, secret in self.users.items():
                role = "viewers" if name == "viewer" else "super_admin"
                self.write(f'    edit "{name}"\n        set accprofile "{role}"\n')
                self.write("        config gui-dashboard\n            edit 1\n--More-- ")
                await self.press()
                self.write("\r            next\n        end\n")
                self.write(f"        set password ENC {digest(secret)}\n    next\n")
            self.write("end\n")
        elif words[0] == "edit" and self.mode == "admin":
            if words[1] not in self.users:
                self.write(f"new entry '{words[1]}' added\n")
            self.mode = self.editing = words[1]
            self.staged = ""
        elif line == "show" and self.editing:
            self.write(f'config system admin\n    edit "{self.editing}"\n')
            self.write("--More-- ")
            await self.press()
            if self.editing in self.remote:
                self.write("\r        set remote-auth enable\n")
            kept = digest(self.users.get(self.editing, ""))
            self.write(f"\r        set password ENC {kept}\n    next\nend\n")
        elif words[:2] == ["set", "password"] and self.editing:
            await self._set(words[2:])
        elif line == "end" and self.mode:
            if self.staged:
                self.users[self.editing] = self.staged
                self.saved = dict(self.users)
            self.mode = "" if self.mode == "global" else above
            self.editing = self.staged = ""
        elif line == "abort" and self.mode:
            self.mode, self.editing, self.staged = above, "", ""
        else:
            self.write(f"Unknown action 0\n\ncommand parse error before '{words[0]}'\n")
            self.write("Command fail. Return code -61\n")

    async def _set(self, values: list[str]) -> None:
        old = self.users[self.editing]
        if self.asks == "7.6":
            given = await self.secret("Please enter current administrator password: ")
            if given != self.users[self.user]:
                self.write("Incorrect password.\nCommand fail. Return code -37\n")
                return
        elif self.asks == "7.2" and values[1:] != [old]:
            self.write("The old password is incorrect.\nCommand fail. Return code -37\n")
            return
        if self.refuses:
            self.write(self.refuses + "\nCommand fail. Return code -49\n")
            return
        self.staged = values[0]


@dataclass
class FakePanos(FakeVendor):
    platform = "paloalto_panos"
    others_pending: bool = True
    committed_by: list[str] = field(default_factory=list)

    def prompt(self) -> str:
        if self.mode:
            return f"[edit]\n{self.user}@ISB-PA-01(active)# "
        return f"{self.user}@ISB-PA-01(active)> "

    async def do(self, line: str) -> None:
        if line == "set cli pager off":
            return
        if line == "set password" and not self.mode:
            old = await self.secret("Enter old password : ")
            await self._new(self.user, old)
        elif line == "configure":
            if self.admin:
                self.write("Entering configuration mode\n")
                self.mode = "configure"
            else:
                self.write("Unknown command: configure\n")
        elif line == "exit" and self.mode:
            self.mode = ""
            self.write("Exiting configuration mode\n")
        elif self.mode and (m := re.fullmatch(r"show mgt-config users (\S+)", line)):
            if m[1] not in self.users:
                self.write(f"Server error : show failed. {m[1]} was not found\n")
                return
            self.write(f"{m[1]} {{\n  permissions {{\n    role-based {{\n      superuser yes;\n")
            self.write("    }\n  }\n")
            if m[1] in self.remote:
                self.write("  authentication-profile radius-isb;\n")
            self.write(f"  phash {digest(self.users[m[1]])};\n}}\n")
        elif self.mode and line == "show mgt-config users":
            self.write("users {\n")
            for name, secret in self.users.items():
                self.write(f"  {name} {{\n    phash {digest(secret)};\n    permissions {{\n")
                role = "superreader" if name == "viewer" else "superuser"
                self.write(f"      role-based {{\n        {role} yes;\n      }}\n    }}\n  }}\n")
            self.write("}\n")
        elif self.mode and (m := re.fullmatch(r"set mgt-config users (\S+) password", line)):
            await self._new(m[1], None)
        elif self.mode and line.startswith("commit partial admin "):
            self.committed_by.append(line.split()[-1])
            self.saved = dict(self.users)
            self.write("Commit job 12 is in progress.\n...55%...100%\n")
            self.write("Configuration committed successfully\n")
        else:
            self.write("Invalid syntax.\n")

    async def _new(self, name: str, old: str | None) -> None:
        new = await self.secret(
            "Enter new password : " if old is not None else "Enter password   : "
        )
        again = await self.secret("Confirm password   : ")
        if old is not None and old != self.users[name]:
            self.write("Server error : Incorrect old password\n")
        elif self.refuses or new != again:
            self.write(f"{self.refuses}\n")
        else:
            self.users[name] = new
            if old is not None:
                self.write("Password changed\n")


@dataclass
class FakeComware(FakeVendor):
    platform = "h3c_comware"
    asks: bool = True
    wants_old: bool = False
    editing: str = ""

    def prompt(self) -> str:
        return f"[isb-h3c-01{self.mode}]" if self.mode else "<isb-h3c-01>"

    async def do(self, line: str) -> None:
        if line == "screen-length disable":
            return
        if m := re.fullmatch(r"display local-user user-name (\S+) class manage", line):
            if not self.admin:
                self.write("Permission denied.\n")
            elif m[1] in self.users:
                self.write("Total 1 local users matched.\n\n")
                self.write(f"Device management user {m[1]}:\n  State:   Active\n")
                self.write("  Service type:  SSH\n  Role:  network-admin\n")
        elif line == "display local-user class manage":
            self.write(f"Total {len(self.users)} local users matched.\n\n")
            for name in self.users:
                role = "network-operator" if name == "viewer" else "network-admin"
                self.write(f"Device management user {name}:\n  State:   Active\n")
                self.write(f"  Service type:  SSH\n  User role list:  {role}\n")
        elif line == "system-view":
            self.write("System View: return to User View with Ctrl+Z.\n")
            self.mode = "-"
        elif self.mode and (m := re.fullmatch(r"local-user (\S+) class manage", line)):
            self.mode, self.editing = f"-luser-manage-{m[1]}", m[1]
        elif line == "password" and self.editing:
            if not self.asks:
                self.write("               ^\n % Incomplete command found at '^' position.\n")
                return
            if self.wants_old:
                assert await self.secret("Old password:") == self.users[self.editing]
            new = await self.secret("Password:")
            if await self.secret("Confirm :") == new:
                self._keep(new)
        elif line.startswith("password simple ") and self.editing:
            self._keep(line.split(" ")[2])
        elif line == "return":
            self.mode = self.editing = ""
        elif line == "save force" and not self.mode:
            self.saved = dict(self.users)
            self.write("Validating file. Please wait...\nConfiguration is saved to device ")
            self.write("successfully.\n")
        else:
            self.write("               ^\n % Unrecognized command found at '^' position.\n")

    def _keep(self, new: str) -> None:
        if self.refuses:
            self.write(self.refuses + "\n")
            return
        self.users[self.editing] = new
        self.write("Updating user information. Please wait ... ...\n")
