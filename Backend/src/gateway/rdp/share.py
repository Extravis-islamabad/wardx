"""The RDP share: capabilities, activation, and the messages of a running session."""

from __future__ import annotations

import struct
from dataclasses import dataclass

from src.gateway.rdp.wire import IO_CHANNEL, SHARE_ID, USER, Cursor, WireError, to_client

DEMAND, CONFIRM, DATA = 1, 3, 7
CONTROL, INPUT, SYNCHRONIZE, REFRESH, SUPPRESS_OUTPUT, SHUTDOWN, FONTS = 20, 28, 31, 33, 35, 36, 39
_SHUTDOWN_DENIED, _FONT_MAP, _ERROR = 37, 40, 47
_REQUEST_CONTROL, _GRANTED, _COOPERATE = 1, 2, 4
_BITMAPS, _NEW_POINTER, _NO_POINTER = 1, 11, 5
_POINTER, _LARGE_POINTER = 8, 27
_FRAGMENT = 16_000  # a fast-path message holds at most 16 KiB


def _control(kind: int, body: bytes) -> bytes:
    head = struct.pack("<HHH", len(body) + 6, kind | 0x10, USER)
    return to_client(IO_CHANNEL, head + body)


def _data(kind: int, body: bytes) -> bytes:
    head = struct.pack("<IBBHBBH", SHARE_ID, 0, 1, len(body) + 18, kind, 0, 0)
    return _control(DATA, head + body)


def _capability(kind: int, body: bytes) -> bytes:
    return struct.pack("<HH", kind, len(body) + 4) + body


def demand_active(width: int, height: int) -> bytes:
    sets = [
        _capability(9, struct.pack("<HH", USER, 0)),
        _capability(1, struct.pack("<8HHBB", 1, 3, 0x0200, 0, 0, 0x0405, 0, 0, 0, 0, 0)),
        _capability(2, struct.pack("<9H2B2H", 32, 1, 1, 1, width, height, 0, 0, 1, 0, 0x08, 1, 0)),
        _capability(
            3,
            b"\0" * 20
            + struct.pack("<6H", 1, 20, 0, 1, 0, 0x2A)
            + b"\0" * 32
            + struct.pack("<HHIIHHHH", 0, 0, 0, 0, 0, 0, 0, 0),
        ),
        _capability(_POINTER, struct.pack("<HHH", 1, 25, 25)),
        _capability(13, struct.pack("<HHIIII", 0x35, 0, 0x409, 4, 0, 12) + b"\0" * 64),
        _capability(14, struct.pack("<HH", 1, 0)),
        _capability(20, struct.pack("<II", 0, 1600)),
        _capability(26, struct.pack("<I", 65535)),
        _capability(_LARGE_POINTER, struct.pack("<H", 1)),
    ]
    combined = struct.pack("<HH", len(sets), 0) + b"".join(sets)
    body = struct.pack("<IHH", SHARE_ID, 4, len(combined)) + b"RDP\0" + combined
    return _control(DEMAND, body + struct.pack("<I", 0))


def large_pointers(cursor: Cursor) -> bool:
    """From the client's confirmation: whether it shows pointers of up to 96 pixels."""
    cursor.take(4 + 2)
    source, _ = cursor.u16(), cursor.u16()
    cursor.take(source)
    count, _ = cursor.u16(), cursor.u16()
    large = False
    for _ in range(count):
        kind, size = cursor.u16(), cursor.u16()
        body = cursor.take(size - 4)
        large |= kind == _LARGE_POINTER and len(body) >= 2 and bool(body[0] & 1)
    return large


def share_message(cursor: Cursor) -> tuple[int, int, Cursor]:
    """(control type, data type or 0, body)."""
    cursor.u16()
    kind = cursor.u16() & 0x0F
    if cursor.left >= 2:
        cursor.u16()
    if kind != DATA:
        return kind, 0, cursor
    cursor.take(8)
    data = cursor.u8()
    if cursor.u8() & 0x20:
        raise WireError("compressed input")
    cursor.take(2)
    return kind, data, cursor


def answer(kind: int, body: Cursor) -> bytes:
    """What the client's side of the finalisation is answered with."""
    if kind == SYNCHRONIZE:
        return _data(SYNCHRONIZE, struct.pack("<HH", 1, USER)) + _data(
            CONTROL, struct.pack("<HHI", _COOPERATE, 0, 0)
        )
    if kind == CONTROL and body.u16() == _REQUEST_CONTROL:
        return _data(CONTROL, struct.pack("<HHI", _GRANTED, USER, IO_CHANNEL - 1))
    if kind == FONTS:
        return _data(_FONT_MAP, struct.pack("<4H", 0, 0, 3, 4))
    if kind == SHUTDOWN:
        return _data(_SHUTDOWN_DENIED, b"")
    return b""


def ended(code: int) -> bytes:
    """Why the session ends, in the client's own words for ``code``."""
    return _data(_ERROR, struct.pack("<I", code))


# ── Pictures ──


@dataclass(frozen=True)
class Tile:
    """A part of the screen; ``data`` is its bottom row first."""

    left: int
    top: int
    width: int
    height: int
    data: bytes
    packed: bool


def _fast(code: int, body: bytes) -> bytes:
    out, parts = [], [body[i : i + _FRAGMENT] for i in range(0, len(body), _FRAGMENT)] or [b""]
    for n, part in enumerate(parts):
        first, last = n == 0, n == len(parts) - 1
        fragment = 0 if first and last else 2 if first else 1 if last else 3
        size = len(part) + 6
        head = struct.pack(">BH", 0, size | 0x8000)
        out.append(head + struct.pack("<BH", code | fragment << 4, len(part)) + part)
    return b"".join(out)


def bitmaps(tiles: list[Tile]) -> bytes:
    """Fast-path updates holding ``tiles``, as many to a message as fit."""
    out: list[bytes] = []
    batch: list[bytes] = []
    size = 0

    def flush() -> None:
        if batch:
            out.append(_fast(_BITMAPS, struct.pack("<HH", 1, len(batch)) + b"".join(batch)))

    for t in tiles:
        rect = struct.pack(
            "<9H",
            t.left,
            t.top,
            t.left + t.width - 1,
            t.top + t.height - 1,
            t.width,
            t.height,
            32,
            0x0401 if t.packed else 0,
            len(t.data),
        )
        if batch and size + len(rect) + len(t.data) > _FRAGMENT - 4:
            flush()
            batch, size = [], 0
        batch.append(rect + t.data)
        size += len(rect) + len(t.data)
    flush()
    return b"".join(out)


def pointer(hot_x: int, hot_y: int, width: int, height: int, pixels: bytes) -> bytes:
    """A pointer image, 32 bits a pixel with alpha, bottom row first."""
    mask = b"\0" * ((width + 15) // 16 * 2 * height)
    head = struct.pack("<8H", 32, 0, hot_x, hot_y, width, height, len(mask), len(pixels))
    return _fast(_NEW_POINTER, head + pixels + mask + b"\0")


def no_pointer() -> bytes:
    return _fast(_NO_POINTER, b"")
