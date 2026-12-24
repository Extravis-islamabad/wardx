"""The local users of network devices, read from their configuration (DISCOVERY.md).

Only reads. The commands and answers are those of the vendors' documentation.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from src.core.enums import Platform
from src.rotation.cli import CliError
from src.rotation.drivers.base import DriverContext, DriverError, FoundAccount, Outcome, StepResult
from src.rotation.drivers.network_cli import CliSession, reason

_MORE = r"--More--\s*\Z"
_PAGES = 200
_REFUSED = re.compile(
    r"^.*(% ?(invalid|incomplete|ambiguous|permission|access denied|authorization)"
    r"|permission denied|not authorized|^\s*error\b|unknown (command|action)|invalid syntax"
    r"|command (parse error|fail)|server error).*$",
    re.IGNORECASE | re.MULTILINE,
)

Users = dict[str, bool]


def _ios(text: str) -> Users:
    """username ali privilege 15 secret 9 ...: a user can have more than one line."""
    users: Users = {}
    for name, rest in re.findall(r"^username (\S+)(.*)$", text, re.MULTILINE):
        users[name] = users.get(name, False) or " privilege 15" in rest
    return users


def _nxos(text: str) -> Users:
    blocks = re.split(r"^\s*user:\s*", text, flags=re.MULTILINE)[1:]
    admin = re.compile(r"roles:.*\b(network|vdc)-admin\b")
    return {b.split()[0]: bool(admin.search(b)) for b in blocks if b.split()}


def _junos(text: str) -> Users:
    users: Users = {"root": True}  # every device has it, without a line of its own
    for name, rest in re.findall(r"^set system login user (\S+)(.*)$", text, re.MULTILINE):
        users[name] = users.get(name, False) or " class super-user" in rest
    return users


def _fortios(text: str) -> Users:
    """edit "name" ... next, one level deep; an entry has sections of its own."""
    users: Users = {}
    depth, name = 0, ""
    for line in (raw.strip("\r ") for raw in text.replace("\r", "\n").splitlines()):
        if line.startswith("config "):
            depth += 1
        elif line == "end":
            depth -= 1
        elif depth == 1 and (m := re.match(r'edit "?([^"]+)"?$', line)):
            name = m[1]
            users[name] = False
        elif depth == 1 and name and line.startswith("set accprofile "):
            users[name] = "super_admin" in line
    return users


def _panos(text: str) -> Users:
    """name { ... superuser yes; ... }, inside "users {" or on its own."""
    users: Users = {}
    inside: list[str] = []
    for line in (raw.strip() for raw in text.splitlines()):
        if line.endswith("{"):
            inside.append(line[:-1].strip().strip('"'))
            if inside[0] == "users" and len(inside) == 1:
                continue
            path = inside[1:] if inside[0] == "users" else inside
            if len(path) == 1:
                users[path[0]] = False
        elif line.startswith("}") and inside:
            inside.pop()
        elif inside and line == "superuser yes;":
            users[inside[1] if inside[0] == "users" else inside[0]] = True
    return users


def _huawei(text: str) -> Users:
    """local-user X ..., without those that only sign in to the network (802.1X, PPP)."""
    levels: dict[str, int] = {}
    services: dict[str, set[str]] = {}
    for name, rest in re.findall(r"^\s*local-user (\S+) (.*)$", text, re.MULTILINE):
        levels.setdefault(name, 0)
        if m := re.search(r"\blevel (\d+)", rest):
            levels[name] = int(m[1])
        if rest.startswith("service-type "):
            services.setdefault(name, set()).update(rest.split()[1:])
    manage = {"ssh", "telnet", "terminal", "http", "ftp"}
    return {n: v >= 3 for n, v in levels.items() if n not in services or services[n] & manage}


def _comware(text: str) -> Users:
    blocks = re.split(r"^\s*Device management user ", text, flags=re.MULTILINE)[1:]
    admin = re.compile(r"\b(network-admin|level-15)\b")
    return {b.split()[0].rstrip(":"): bool(admin.search(b)) for b in blocks if b.split()}


@dataclass(frozen=True)
class _Listing:
    command: str
    parse: Callable[[str], Users]
    # Typed first, to get to where the command works, and after it.
    enter: str | None = None
    leave: str | None = None


_LISTINGS = {
    Platform.CISCO_IOS: _Listing("show running-config | include ^username ", _ios),
    Platform.CISCO_NXOS: _Listing("show user-account", _nxos),
    Platform.JUNIPER_JUNOS: _Listing("show configuration system login | display set", _junos),
    Platform.FORTINET_FORTIOS: _Listing("show system admin", _fortios),
    Platform.PALOALTO_PANOS: _Listing("show mgt-config users", _panos, "configure", "exit"),
    Platform.HUAWEI_VRP: _Listing("display current-configuration | include local-user ", _huawei),
    Platform.H3C_COMWARE: _Listing("display local-user class manage", _comware),
}


async def said_by(session: CliSession, command: str, wait: float) -> str:
    """What a command shows, page by page where the device stops for that."""
    session.cli.send(command)
    said = ""
    for _ in range(_PAGES):
        which, text = await session.cli.expect(session.prompt, _MORE, timeout=wait)
        said += text
        if which == 0:
            return said.partition("\n")[2]
        session.cli.send(" ", enter="")
    raise CliError("the list of users does not end")


def refuse(detail: str) -> DriverError:
    return DriverError(StepResult(Outcome.REJECTED_BY_DEVICE, detail[:300]))


async def list_users(platform: str, session: CliSession, ctx: DriverContext) -> list[FoundAccount]:
    how, wait = _LISTINGS[platform], ctx.command_timeout
    try:
        if how.enter:
            await session.run(how.enter, timeout=wait)
        text = await said_by(session, how.command, wait)
        if platform == Platform.FORTINET_FORTIOS and _REFUSED.search(text):
            # With virtual domains, administrators are kept one level down.
            await session.run("config global", timeout=wait)
            text = await said_by(session, how.command, wait)
            await session.run("end", timeout=wait)
        if how.leave:
            await session.run(how.leave, timeout=wait)
    except CliError as exc:
        detail = f"could not list the accounts: {reason(exc)}"
        raise DriverError(StepResult(Outcome.UNREACHABLE, detail)) from exc
    if why := _REFUSED.search(text):
        who = session.login.username
        raise refuse(f"{who} may not list the accounts: {why.group(0).strip()}")
    return [FoundAccount(name, admin) for name, admin in how.parse(text).items()]
