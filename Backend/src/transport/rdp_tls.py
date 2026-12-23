"""The TLS certificate a remote desktop host presents, read before any login.

RDP starts in the clear: the client says which protections it supports (MS-RDPBCGR 2.2.1.1)
and the host picks one, then TLS begins. Nothing but that request is sent. A host that only
offers the old RDP encryption has no certificate to check and is refused.
"""

from __future__ import annotations

import asyncio
import struct
from dataclasses import dataclass

from src.transport.db_tls import fetch_certificate
from src.transport.routeros_api import Unavailable

_TLS, _NLA = 1, 2
# TPKT header, X.224 connection request, then the request for TLS or network level login.
_REQUEST = bytes.fromhex("030000130ee000000000000100080003000000")
_RESPONSE, _FAILURE = 2, 3
_FAILURES = {
    1: "the host requires TLS",
    2: "the host does not allow TLS",
    3: "the host has no certificate for remote desktop",
    5: "the host requires network level authentication",
}
NO_TLS = "the host only offers the old RDP encryption, which cannot be checked"


@dataclass(frozen=True)
class RdpIdentity:
    pem: str
    fingerprint: str
    # What to ask for when signing in: "nla" or "tls".
    security: str


async def probe(host: str, port: int, wait_seconds: float) -> RdpIdentity:
    chosen = 0

    async def preface(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal chosen
        writer.write(_REQUEST)
        await writer.drain()
        head = await reader.readexactly(4)
        length = struct.unpack(">H", head[2:])[0]
        if head[0] != 3 or not 11 <= length <= 512:
            raise Unavailable("this is not a remote desktop service")
        answer = await reader.readexactly(length - 4)
        if answer[1] & 0xF0 != 0xD0:
            raise Unavailable("the host refused the connection")
        if len(answer) < 15:  # no negotiation: a host that predates TLS
            raise Unavailable(NO_TLS)
        kind, value = answer[7], struct.unpack("<I", answer[11:15])[0]
        if kind == _FAILURE:
            raise Unavailable(_FAILURES.get(value, f"the host refused TLS (code {value})"))
        if kind != _RESPONSE or value not in (_TLS, _NLA):
            raise Unavailable(NO_TLS)
        chosen = value

    pem, fingerprint = await fetch_certificate(preface, host, port, wait_seconds)
    return RdpIdentity(pem, fingerprint, "nla" if chosen == _NLA else "tls")


def freerdp_fingerprint(fingerprint: str) -> str:
    """The pin as FreeRDP compares it: ``sha256:aa:bb:...``."""
    return f"sha256:{fingerprint.lower()}"
