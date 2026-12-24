"""A web server on this machine that answers like ServiceNow and like BMC Remedy."""

from __future__ import annotations

import asyncio
import base64
import json
import re
from urllib.parse import parse_qs, unquote, urlsplit

from tests.tls_support import make_cert, server_context

LOGIN = ("pamx", "ticket-pw-1")  # gitleaks:allow
TOKEN = "eyJ.fake.token"  # gitleaks:allow


def record(number: str, state="In Progress", active=True, who="", email="") -> dict:
    return {
        "number": number,
        "state": state,
        "active": active,
        "who": who,
        "email": email,
    }


class FakeTickets:
    def __init__(self) -> None:
        self.cert = make_cert("127.0.0.1")
        self.tickets: dict[str, dict] = {}
        self.notes: list[tuple[str, str]] = []
        self.calls: list[str] = []
        # Answer this instead, once each.
        self.codes: list[int] = []
        self.logged_out = 0

    async def __aenter__(self) -> FakeTickets:
        self._server = await asyncio.start_server(
            self._serve, "127.0.0.1", 0, ssl=server_context(self.cert)
        )
        self.url = f"https://127.0.0.1:{self._server.sockets[0].getsockname()[1]}"
        return self

    async def __aexit__(self, *_) -> None:
        self._server.close()

    async def _serve(self, reader, writer) -> None:
        head = (await reader.readuntil(b"\r\n\r\n")).decode()
        lines = head.split("\r\n")
        headers = {k.lower(): v.strip() for k, _, v in (x.partition(":") for x in lines[1:])}
        body = await reader.readexactly(int(headers.get("content-length", 0)))
        method, target, _ = lines[0].split(" ")
        self.calls.append(f"{method} {unquote(target)}")
        parts = urlsplit(target)
        args = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if self.codes:
            code, answer = self.codes.pop(0), ""
        elif parts.path.startswith("/api/now/"):
            code, answer = self._servicenow(method, parts.path, args, headers, body)
        else:
            code, answer = self._remedy(method, unquote(parts.path), args, headers, body)
        data = answer.encode() if isinstance(answer, str) else json.dumps(answer).encode()
        writer.write(
            f"HTTP/1.1 {code} X\r\nContent-Length: {len(data)}\r\n"
            f"Location: https://elsewhere.example\r\nConnection: close\r\n\r\n".encode()
            + data
        )
        await writer.drain()
        writer.close()

    def _servicenow(self, method, path, args, headers, body):
        login = base64.b64encode(":".join(LOGIN).encode()).decode()
        if headers.get("authorization") != f"Basic {login}":
            return 401, {"error": {"message": "User Not Authenticated"}}
        assert path.startswith("/api/now/table/task")
        if method == "PATCH":
            number = path.rsplit("/id-", 1)[1]
            self.notes.append((number, json.loads(body)["work_notes"]))
            return 200, {"result": {"sys_id": f"id-{number}"}}
        number = re.fullmatch(r"number=([^^]+)", args["sysparm_query"])[1]
        found = self.tickets.get(number.upper())
        if not found:
            return 200, {"result": []}
        both = {
            "sys_id": f"id-{found['number']}",
            "number": found["number"],
            "active": "true" if found["active"] else "false",
            "short_description": "Replace a line card",
            "assigned_to.user_name": found["who"],
            "assigned_to.email": found["email"],
        }
        row = {k: {"value": v, "display_value": v} for k, v in both.items()}
        row["state"] = {"value": "2", "display_value": found["state"]}
        return 200, {"result": [{k: row[k] for k in args["sysparm_fields"].split(",")}]}

    def _remedy(self, method, path, args, headers, body):
        if path == "/api/jwt/login":
            form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
            good = (form.get("username"), form.get("password")) == LOGIN
            return (200, TOKEN) if good else (401, "")
        assert headers.get("authorization") == f"AR-JWT {TOKEN}"
        if path == "/api/jwt/logout":
            self.logged_out += 1
            return 204, ""
        form = path.removeprefix("/api/arsys/v1/entry/")
        if method == "POST":
            values = json.loads(body)["values"]
            assert form in ("HPD:WorkLog", "CHG:WorkLog")
            key = "Incident Number" if form.startswith("HPD") else "Infrastructure Change ID"
            self.notes.append((values[key], values["Detailed Description"]))
            return 201, ""
        field, number = re.fullmatch(r"'([^']+)'=\"([^\"]+)\"", args["q"]).groups()
        found = self.tickets.get(number.upper())
        fields = args["fields"].removeprefix("values(").removesuffix(")").split(",")
        if not found:
            return 200, {"entries": []}
        values = {
            field: found["number"],
            "Status": found["state"],
            "Change Request Status": found["state"],
            "Assignee Login ID": found["who"] or None,
            "ASLOGID": found["who"] or None,
        }
        return 200, {"entries": [{"values": {k: values[k] for k in fields if k in values}}]}
