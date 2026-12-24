"""The ``pamx`` command.

pamx init                              sign this machine's application in, once
pamx get db-01 --user app              print a password
pamx run -e DB_PASSWORD=db-01/app -- ./start.sh
                                       start a program with passwords in its environment
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import subprocess
import sys
from collections.abc import Sequence

from pamx import __version__, settings
from pamx.client import Client, ConfigError, Credential, PamxError, Refused, Unreachable

KINDS = ("ssh", "api", "enable", "snmp")
FAILED, NOT_FOUND, UNREACHABLE, NOT_SET_UP = 1, 3, 4, 5


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pamx", description="Fetch passwords and keys from PAMX at run time."
    )
    parser.add_argument("--version", action="version", version=f"pamx {__version__}")
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    init = commands.add_parser("init", help="save the address and the client secret")
    init.add_argument("--url", help="for example https://pamx.example.com")
    init.add_argument("--client-id")
    init.add_argument("--ca-file", help="PEM of the CA that signed PAMX's certificate")
    init.add_argument(
        "--secret-stdin", action="store_true", help="read the client secret from standard input"
    )

    commands.add_parser("check", help="see whether PAMX answers and accepts the secret")

    get = commands.add_parser("get", help="print one credential")
    get.add_argument("target", help="the target's name in PAMX, or an account ID with --by id")
    get.add_argument("-u", "--user", help="which account, when there are several")
    get.add_argument("-k", "--kind", choices=KINDS, default="ssh", help="ssh: password or SSH key")
    get.add_argument("--by", choices=("name", "address", "external_ref", "id"), default="name")
    get.add_argument("-f", "--field", help="which part, for example private_key or username")
    get.add_argument("--json", action="store_true", help="everything, as JSON")

    run = commands.add_parser("run", help="start a program with credentials in its environment")
    run.add_argument(
        "-e",
        "--env",
        action="append",
        required=True,
        metavar="NAME=TARGET[/USER[#FIELD]]",
        help="can be given several times",
    )
    run.add_argument("-k", "--kind", choices=KINDS, default="ssh")
    run.add_argument("program", nargs=argparse.REMAINDER, metavar="-- program ...")
    return parser


def _part(found: Credential, field: str | None) -> str:
    if field in ("username", "address", "target", "account_id"):
        return str(getattr(found, field))
    return found.value(field)


def _init(args: argparse.Namespace) -> int:
    url = args.url or input("Address of PAMX (https://...): ").strip()
    client_id = args.client_id or input("Client ID: ").strip()
    if args.secret_stdin:
        secret = sys.stdin.readline().strip()
    else:
        secret = getpass.getpass("Client secret: ").strip()
    Client(url, client_id, secret, ca_file=args.ca_file).check()
    where = settings.save(url, client_id, secret, args.ca_file)
    print(f"PAMX accepts this application. Saved in {where}")
    return 0


def _get(args: argparse.Namespace) -> int:
    client = Client.from_env()
    if args.by == "id":
        found = client.get_account(args.target)
    else:
        found = client.get(args.target, username=args.user, kind=args.kind, by=args.by)
    if args.json:
        shown = {
            "target": found.target,
            "address": found.address,
            "username": found.username,
            "kind": found.kind,
            "account_id": found.account_id,
            "version_id": found.version_id,
            "secret": found.secret,
        }
        print(json.dumps(shown, indent=2))
    else:
        text = _part(found, args.field)
        print(text, end="" if text.endswith("\n") else "\n")
    return 0


def _wanted(text: str) -> tuple[str, str, str | None, str | None]:
    name, equals, rest = text.partition("=")
    rest, _, field = rest.partition("#")
    target, _, user = rest.partition("/")
    if not equals or not name.replace("_", "a").isalnum() or name[0].isdigit() or not target:
        raise ConfigError(f"Not NAME=TARGET/USER: {text}")
    return name, target, user or None, field or None


def _run(args: argparse.Namespace) -> int:
    program = args.program[1:] if args.program[:1] == ["--"] else args.program
    if not program:
        raise ConfigError("Say which program to start, after --")
    wanted = [_wanted(e) for e in args.env]
    client = Client.from_env()
    env = dict(os.environ)
    for name, target, user, field in wanted:
        env[name] = _part(client.get(target, username=user, kind=args.kind), field)
    # The program gets what it was meant to get, not the key to everything else.
    env.pop("PAMX_CLIENT_SECRET", None)
    try:
        if os.name == "posix":
            sys.stdout.flush()
            os.execvpe(program[0], program, env)
        return subprocess.run(program, env=env).returncode
    except OSError as exc:
        raise ConfigError(f"{program[0]} cannot be started: {exc.strerror}") from None


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "init":
            return _init(args)
        if args.command == "check":
            Client.from_env().check()
            print("PAMX answers and accepts this application.")
            return 0
        return _get(args) if args.command == "get" else _run(args)
    except PamxError as exc:
        print(f"pamx: {exc}", file=sys.stderr)
        if isinstance(exc, Refused):
            return NOT_FOUND if exc.code.startswith("credential_") else FAILED
        return UNREACHABLE if isinstance(exc, Unreachable) else NOT_SET_UP
    except (KeyboardInterrupt, EOFError):
        return 130


if __name__ == "__main__":
    sys.exit(main())
