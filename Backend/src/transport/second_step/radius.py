"""A RADIUS client (RFC 2865, 2869) for one question: is this code this person's?

RADIUS hides the code with MD5 and a shared secret, nothing more, and an answer without a
Message-Authenticator can be forged (BlastRADIUS, CVE-2024-3596). So one is always sent, first
in the packet, and an answer without a right one is treated as if it had not come.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
import socket
import struct
from dataclasses import dataclass

from src.contracts.dto.identity.second_step_dto import MoreDTO
from src.transport import webhook
from src.transport.second_step import Refused, Unavailable

PORT = 1812
_REQUEST, _ACCEPT, _REJECT, _CHALLENGE = 1, 2, 3, 11
_USER_NAME, _USER_PASSWORD, _REPLY, _STATE = 1, 2, 18, 24
_CALLING_STATION, _NAS_IDENTIFIER, _MESSAGE_AUTHENTICATOR = 31, 32, 80
# The same packet again, in case it got lost. Servers know it by its ID and authenticator and
# do not ask the person twice.
_AGAIN = 5.0
_MAX_CODE = 128


@dataclass(frozen=True)
class Question:
    username: str
    code: str
    source_ip: str | None = None
    state: bytes | None = None


def _md5(*parts: bytes) -> bytes:
    return hashlib.md5(b"".join(parts), usedforsecurity=False).digest()


def _attribute(kind: int, value: bytes) -> bytes:
    if len(value) > 253:
        raise Refused("The name or the code is too long for RADIUS")
    return bytes((kind, len(value) + 2)) + value


def hide(code: bytes, secret: bytes, authenticator: bytes) -> bytes:
    """RFC 2865 5.2: the code, XORed with a chain of MD5s."""
    code = code + bytes(-len(code) % 16 or (0 if code else 16))
    out, last = b"", authenticator
    for start in range(0, len(code), 16):
        pad = _md5(secret, last)
        last = bytes(a ^ b for a, b in zip(code[start : start + 16], pad, strict=True))
        out += last
    return out


def _signature(packet: bytes, secret: bytes) -> bytes:
    return hmac.new(secret, packet, "md5").digest()


def request(question: Question, secret: bytes) -> bytes:
    code = question.code.encode()
    if len(code) > _MAX_CODE:
        raise Refused("The code is too long")
    authenticator = secrets.token_bytes(16)
    attributes = [
        _attribute(_MESSAGE_AUTHENTICATOR, bytes(16)),
        _attribute(_USER_NAME, question.username.encode()),
        _attribute(_USER_PASSWORD, hide(code, secret, authenticator)),
        _attribute(_NAS_IDENTIFIER, b"PAMX"),
    ]
    if question.source_ip:
        attributes.append(_attribute(_CALLING_STATION, question.source_ip.encode()))
    if question.state:
        attributes.append(_attribute(_STATE, question.state))
    body = b"".join(attributes)
    head = struct.pack(">BBH", _REQUEST, secrets.randbelow(256), 20 + len(body)) + authenticator
    signature = _signature(head + body, secret)
    return head + body[:2] + signature + body[18:]


def _attributes(body: bytes) -> list[tuple[int, int, bytes]]:
    """(kind, where the value starts, value)."""
    found, at = [], 0
    while at < len(body):
        length = body[at + 1] if at + 1 < len(body) else 0
        if length < 2 or at + length > len(body):
            raise ValueError("malformed attribute")
        found.append((body[at], at + 2, body[at + 2 : at + length]))
        at += length
    return found


def answer(packet: bytes, sent: bytes, secret: bytes) -> tuple[int, dict[int, bytes]] | None:
    """(code, attributes) of a genuine answer to ``sent``; None for anything else."""
    if len(packet) < 20 or packet[1] != sent[1]:
        return None
    length = struct.unpack(">H", packet[2:4])[0]
    if not 20 <= length <= len(packet):
        return None
    head, given, body = packet[:4], packet[4:20], packet[20:length]
    asked = sent[4:20]
    if not hmac.compare_digest(given, _md5(head, asked, body, secret)):
        return None
    try:
        attributes = _attributes(body)
    except ValueError:
        return None
    signatures = [(at, value) for kind, at, value in attributes if kind == _MESSAGE_AUTHENTICATOR]
    if len(signatures) != 1 or len(signatures[0][1]) != 16:
        return None
    at, signature = signatures[0]
    unsigned = head + asked + body[:at] + bytes(16) + body[at + 16 :]
    if not hmac.compare_digest(signature, _signature(unsigned, secret)):
        return None
    joined: dict[int, bytes] = {}
    for kind, _, value in attributes:
        joined[kind] = joined.get(kind, b"") + value
    return packet[0], joined


def parse_server(text: str) -> tuple[str, int]:
    """host, host:port or [IPv6]:port."""
    host, port = text, str(PORT)
    if text.startswith("["):
        host, closed, rest = text[1:].partition("]")
        port = rest[1:] if rest.startswith(":") else (port if closed and not rest else "")
    elif text.count(":") == 1:
        host, _, port = text.partition(":")
    ok = host and all(c.isalnum() or c in ".-_:" for c in host) and host.isascii()
    if not ok or not port.isascii() or not port.isdigit() or not 0 < int(port) < 65536:
        raise ValueError(f"{text} is not a server's address")
    return host, int(port)


async def _exchange(server: str, packet: bytes, secret: bytes, patience: float):
    host, port = parse_server(server)
    try:
        address = await webhook.resolve(host, port)
    except webhook.WebhookError as exc:
        raise Unavailable(str(exc)) from exc
    loop = asyncio.get_running_loop()
    kind = socket.AF_INET6 if ":" in address else socket.AF_INET
    forged = False
    with socket.socket(kind, socket.SOCK_DGRAM) as sock:
        sock.setblocking(False)
        try:
            # Connected, so only that server's packets arrive, and "nobody there" does too.
            sock.connect((address, port))
            async with asyncio.timeout(patience):
                while True:
                    await loop.sock_sendall(sock, packet)
                    try:
                        async with asyncio.timeout(_AGAIN):
                            while True:
                                data = await loop.sock_recv(sock, 4096)
                                good = answer(data, packet, secret)
                                if good is not None:
                                    return good
                                forged = True
                    except TimeoutError:
                        continue
        except TimeoutError as exc:
            raise Unavailable(
                f"{host} answered without a right Message-Authenticator: the shared secret "
                "differs, or the server does not send one"
                if forged
                else f"{host} did not answer. Is PAMX registered there as a client?"
            ) from exc
        except OSError as exc:
            raise Unavailable(f"{host} could not be reached") from exc


def _text(value: bytes) -> str:
    """What a server wants the person to read, without anything a terminal would act on."""
    said = value.decode("utf-8", "replace")
    return "".join(c if c.isprintable() else " " for c in said).strip()[:300]


async def ask(
    servers: list[str], secret: str, question: Question, patience: float
) -> tuple[MoreDTO | None, int]:
    """(None when the person passed, or what is asked next; which server answered). The next
    server is asked only when one says nothing. Raises Refused or Unavailable."""
    shared, problems = secret.encode(), []
    for number, server in enumerate(servers):
        try:
            code, attributes = await _exchange(server, request(question, shared), shared, patience)
        except Unavailable as exc:
            problems.append(str(exc))
            continue
        said = _text(attributes.get(_REPLY, b""))
        if code == _ACCEPT:
            return None, number
        if code == _CHALLENGE and attributes.get(_STATE):
            return MoreDTO(said or "Enter the next code", attributes[_STATE].hex()), number
        if code == _REJECT:
            raise Refused(said or "The code was not accepted")
        problems.append(f"{server} gave an answer PAMX does not understand")
    raise Unavailable("; ".join(problems) or "No server is set")
