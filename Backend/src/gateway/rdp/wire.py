"""The RDP connection sequence as a server speaks it (MS-RDPBCGR), down to plain bytes.

Only what a current client needs: TLS from the first message on (never the old RDP
encryption), 32-bit colour, one-shot sign-in by the user name. Everything here parses input
from people who have not proved anything yet: each read is bounded and a surprise ends the
connection (``WireError``).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

MAX_PACKET = 65535
USER, IO_CHANNEL, SHARE_ID = 1002, 1003, 0x000103EA
FIRST_CHANNEL = 1004
_MAX_CHANNELS = 31
TLS = 1
ERECT_DOMAIN, _LEAVE, ATTACH_USER, JOIN_CHANNEL, SEND_DATA = 1, 8, 10, 14, 25
_INFO_PACKET, _LICENSE = 0x0040, 0x0080
_UNICODE = 0x0010
_WANT_32BPP = 0x0002


class WireError(Exception):
    """Not a client this server can serve."""


class Cursor:
    def __init__(self, data: bytes) -> None:
        self._data = data
        self._at = 0

    @property
    def left(self) -> int:
        return len(self._data) - self._at

    def take(self, count: int) -> bytes:
        if count < 0 or count > self.left:
            raise WireError("message too short")
        self._at += count
        return self._data[self._at - count : self._at]

    def rest(self) -> bytes:
        return self.take(self.left)

    def u8(self) -> int:
        return self.take(1)[0]

    def u16(self) -> int:
        return int.from_bytes(self.take(2), "little")

    def u32(self) -> int:
        return int.from_bytes(self.take(4), "little")

    def be16(self) -> int:
        return int.from_bytes(self.take(2), "big")

    def per_length(self) -> int:
        first = self.u8()
        return (first & 0x7F) << 8 | self.u8() if first & 0x80 else first

    def ber_length(self) -> int:
        first = self.u8()
        if first < 0x80:
            return first
        if first & 0x7F not in (1, 2):
            raise WireError("unexpected length")
        return int.from_bytes(self.take(first & 0x7F), "big")


# ── Envelopes ──


def tpkt(payload: bytes) -> bytes:
    return struct.pack(">BBH", 3, 0, len(payload) + 4) + payload


def _x224(payload: bytes) -> bytes:
    return tpkt(b"\x02\xf0\x80" + payload)


def _per(length: int) -> bytes:
    return struct.pack(">H", length | 0x8000)


def _ber(length: int) -> bytes:
    return b"\x82" + struct.pack(">H", length)


def to_client(channel: int, payload: bytes) -> bytes:
    """One message on a channel (MCS send-data indication)."""
    head = struct.pack(">BHHB", 0x68, USER - 1001, channel, 0x70)
    return _x224(head + _per(len(payload)) + payload)


# ── Negotiation, before TLS ──


def asked_for(packet: bytes) -> int:
    """The security protocols a connection request offers; 0 is the old RDP encryption."""
    cursor = Cursor(packet)
    cursor.u8()
    if cursor.u8() & 0xF0 != 0xE0:
        raise WireError("not a connection request")
    cursor.take(5)
    rest = cursor.rest()
    if rest.startswith(b"Cookie:"):
        rest = rest.partition(b"\r\n")[2]
    if len(rest) < 8 or rest[0] != 1:
        return 0
    return int.from_bytes(rest[4:8], "little")


def negotiated(*, tls: bool) -> bytes:
    answer = struct.pack("<BBHI", 2, 0x01, 8, TLS) if tls else struct.pack("<BBHI", 3, 0, 8, 1)
    return tpkt(b"\x0e\xd0\x00\x00\x12\x34\x00" + answer)


# ── Conference ──


@dataclass
class Client:
    width: int
    height: int
    channels: list[str] = field(default_factory=list)

    def channel(self, name: str) -> int | None:
        return FIRST_CHANNEL + self.channels.index(name) if name in self.channels else None


def mcs(packet: bytes) -> Cursor:
    cursor = Cursor(packet)
    if cursor.take(3) != b"\x02\xf0\x80":
        raise WireError("not a data message")
    return cursor


def read_connect(packet: bytes) -> Client:
    cursor = mcs(packet)
    if cursor.take(2) != b"\x7f\x65":
        raise WireError("not a conference request")
    cursor.ber_length()
    for _ in range(6):  # selectors, the upward flag, three sets of limits
        cursor.u8()
        cursor.take(cursor.ber_length())
    cursor.u8()
    data = cursor.take(cursor.ber_length())
    _, key, blocks = data.partition(b"Duca")
    if not key:
        raise WireError("no client data")
    blocks = Cursor(blocks)
    blocks.per_length()
    client: Client | None = None
    channels: list[str] = []
    while blocks.left >= 4:
        kind, size = blocks.u16(), blocks.u16()
        block = Cursor(blocks.take(size - 4))
        if kind == 0xC001:
            client = _core(block)
        elif kind == 0xC003:
            count = block.u32()
            if count > _MAX_CHANNELS:
                raise WireError("too many channels")
            for _ in range(count):
                channels.append(block.take(8).split(b"\0")[0].decode("ascii", "replace").lower())
                block.take(4)
    if client is None:
        raise WireError("no client data")
    client.channels = channels
    return client


def _core(block: Cursor) -> Client:
    block.take(4)
    width, height = block.u16(), block.u16()
    # Through to the capability flags: names, keyboard, product and colour depths.
    block.take(2 + 2 + 4 + 4 + 32 + 4 + 4 + 4 + 64 + 2 + 2 + 4 + 2 + 2)
    if not block.u16() & _WANT_32BPP:
        raise WireError("32-bit colour is needed")
    return Client(width, height)


def connected(client: Client, asked: int) -> bytes:
    """``asked`` is repeated to the client, which notices so if it was changed on the way."""
    core = struct.pack("<HHIII", 0x0C01, 16, 0x00080004, asked, 0)
    security = struct.pack("<HHII", 0x0C02, 12, 0, 0)
    ids = b"".join(struct.pack("<H", FIRST_CHANNEL + n) for n in range(len(client.channels)))
    ids += b"\0\0" * (len(client.channels) % 2)
    network = struct.pack("<HHHH", 0x0C03, 8 + len(ids), IO_CHANNEL, len(client.channels)) + ids
    blocks = core + security + network
    gcc = bytes.fromhex("000500147c00012a14760a01010001c0004d63446e") + _per(len(blocks)) + blocks
    limits = b"".join(
        b"\x02" + bytes([len(v)]) + v
        for v in (b"\x22", b"\x03", b"\x00", b"\x01", b"\x00", b"\x01", b"\x00\xff\xf8", b"\x02")
    )
    body = b"\x0a\x01\x00\x02\x01\x00\x30" + bytes([len(limits)]) + limits
    body += b"\x04" + _ber(len(gcc)) + gcc
    return _x224(b"\x7f\x66" + _ber(len(body)) + body)


def user_attached() -> bytes:
    return _x224(b"\x2e\x00" + struct.pack(">H", USER - 1001))


def channel_joined(channel: int) -> bytes:
    return _x224(b"\x3e\x00" + struct.pack(">HHH", USER - 1001, channel, channel))


def goodbye() -> bytes:
    return _x224(b"\x21\x80")


def from_client(cursor: Cursor) -> tuple[int, Cursor] | None:
    """(channel, what was sent on it); None when the client leaves."""
    kind = cursor.u8() >> 2
    if kind == _LEAVE:
        return None
    if kind != SEND_DATA:
        raise WireError("unexpected message")
    cursor.take(2)
    channel = cursor.be16()
    cursor.u8()
    return channel, Cursor(cursor.take(cursor.per_length()))


# ── Sign-in ──


def read_user_name(cursor: Cursor) -> str:
    """The user name of the client's info packet; its password, if any, is not looked at."""
    if not cursor.u16() & _INFO_PACKET:
        raise WireError("not a sign-in")
    cursor.take(2 + 4)
    wide = 2 if cursor.u32() & _UNICODE else 1
    domain, user = cursor.u16(), cursor.u16()
    cursor.take(6 + domain + wide)
    name = cursor.take(user)
    return name.decode("utf-16-le" if wide == 2 else "latin-1", "replace")


def licensed() -> bytes:
    """No licence is needed: the short way out of the licensing step."""
    body = struct.pack("<BBHIIHH", 0xFF, 0x03, 16, 7, 2, 4, 0)
    return to_client(IO_CHANNEL, struct.pack("<HH", _LICENSE, 0) + body)
