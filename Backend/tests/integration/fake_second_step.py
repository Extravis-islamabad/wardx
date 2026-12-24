"""A RADIUS server (built with somebody else's library, pyrad) and a Duo on this machine."""

from __future__ import annotations

import asyncio
import base64
import json
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl

from pyrad import packet
from pyrad.dictionary import Dictionary

from src.transport.second_step.duo import signature
from tests.tls_support import make_cert, server_context

SHARED = "radius-shared-1"  # gitleaks:allow
DUO_KEYS = ("DITESTTESTTESTTESTTE", "duo-secret-key-for-the-tests-1234567890")  # gitleaks:allow

_WORDS = """
ATTRIBUTE User-Name 1 string
ATTRIBUTE User-Password 2 string encrypt=1
ATTRIBUTE Reply-Message 18 string
ATTRIBUTE State 24 octets
ATTRIBUTE Calling-Station-Id 31 string
ATTRIBUTE NAS-Identifier 32 string
ATTRIBUTE Message-Authenticator 80 octets
"""


class FakeRadius(asyncio.DatagramProtocol):
    """Lets in whoever sends 246810, or "push" while ``approves``. "more" is asked further."""

    def __init__(self, tmp_path) -> None:
        words = tmp_path / "dictionary"
        words.write_text(_WORDS)
        self.words = Dictionary(str(words))
        self.asked: list[tuple[str, str]] = []
        self.approves = True
        self.signs = True
        self.secret = SHARED.encode()
        self.drops = 0

    async def __aenter__(self) -> FakeRadius:
        loop = asyncio.get_running_loop()
        self.transport, _ = await loop.create_datagram_endpoint(
            lambda: self, local_addr=("127.0.0.1", 0)
        )
        self.address = f"127.0.0.1:{self.transport.get_extra_info('sockname')[1]}"
        return self

    async def __aexit__(self, *_) -> None:
        self.transport.close()

    def datagram_received(self, data, where) -> None:
        if self.drops:
            self.drops -= 1
            return
        got = packet.AuthPacket(packet=data, secret=self.secret, dict=self.words)
        assert got.message_authenticator and got.verify_message_authenticator()
        assert got["NAS-Identifier"] == ["PAMX"]
        name, code = got["User-Name"][0], got.PwDecrypt(got["User-Password"][0])
        self.asked.append((name, code))
        reply = got.CreateReply()
        good = code == "246810" or (code == "push" and self.approves)
        if "State" in got:
            assert got["State"] == [b"round-2"]
            good = code == "blue"
        elif code == "more":
            reply.AddAttribute("Reply-Message", "Your\x1b[31m colour?")
            reply.AddAttribute("State", b"round-2")
            good = None
        elif not good:
            reply.AddAttribute("Reply-Message", "Wrong token")
        reply.code = {
            True: packet.AccessAccept,
            False: packet.AccessReject,
            None: packet.AccessChallenge,
        }[good]
        if self.signs:
            reply.add_message_authenticator()
        else:  # pyrad signs of itself when the request was signed
            reply.message_authenticator = None
            reply.pop(80, None)
        self.transport.sendto(reply.ReplyPacket(), where)


class FakeDuo:
    """``person`` is what preauth says, ``phone`` how a push goes. 135790 is a good passcode."""

    def __init__(self) -> None:
        self.cert = make_cert("127.0.0.1")
        self.person, self.phone = "auth", "allow"
        self.calls: list[tuple[str, dict]] = []
        self.waits = 0

    async def __aenter__(self) -> FakeDuo:
        self._server = await asyncio.start_server(
            self._serve, "127.0.0.1", 0, ssl=server_context(self.cert)
        )
        self.url = f"https://127.0.0.1:{self._server.sockets[0].getsockname()[1]}"
        return self

    async def __aexit__(self, *_) -> None:
        self._server.close()

    async def _serve(self, reader, writer) -> None:
        lines = (await reader.readuntil(b"\r\n\r\n")).decode().split("\r\n")
        headers = {k.lower(): v.strip() for k, _, v in (x.partition(":") for x in lines[1:])}
        body = await reader.readexactly(int(headers.get("content-length", 0)))
        method, address, _ = lines[0].split(" ")
        path, _, query = address.partition("?")
        params = json.loads(body) if body else dict(parse_qsl(query))
        parsedate_to_datetime(headers["date"])
        key, signed = base64.b64decode(headers["authorization"][6:]).decode().split(":")
        good = signature(
            DUO_KEYS[1],
            date=headers["date"],
            method=method,
            host="api-1a2b3c4d.duosecurity.com",
            path=path,
            query=query,
            body=body,
        )
        self.calls.append((path.rsplit("/", 1)[1], params))
        if (key, signed) != (DUO_KEYS[0], good):
            code, said = 401, {"stat": "FAIL", "code": 40103, "message": "Invalid signature"}
        else:
            code, said = self._answer(path.rsplit("/", 1)[1], params)
        data = json.dumps(said).encode()
        head = f"HTTP/1.1 {code} X\r\nContent-Length: {len(data)}\r\nConnection: close\r\n\r\n"
        writer.write(head.encode() + data)
        await writer.drain()
        writer.close()

    def _answer(self, what: str, params: dict) -> tuple[int, dict]:
        if what == "preauth":
            return 200, {"stat": "OK", "response": {"result": self.person, "status_msg": "No."}}
        if what == "auth" and params["factor"] == "passcode":
            result = "allow" if params["passcode"] == "135790" else "deny"
            return 200, {
                "stat": "OK",
                "response": {
                    "result": result,
                    "status": result,
                    "status_msg": "Incorrect passcode.",
                },
            }
        if what == "auth":
            assert params["async"] == "1" and params["device"] == "auto"
            return 200, {"stat": "OK", "response": {"txid": "tx~1/2"}}
        assert params == {"txid": "tx~1/2"}
        if self.waits:
            self.waits -= 1
            if self.waits % 2:
                return 400, {"stat": "FAIL", "code": 40002, "message": "Invalid request"}
            return 200, {"stat": "OK", "response": {"result": "waiting", "status": "pushed"}}
        result = "allow" if self.phone == "allow" else "deny"
        return 200, {"stat": "OK", "response": {"result": result, "status": self.phone}}
