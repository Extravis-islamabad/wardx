"""The parts of the RDP door: the wire, the picture, keys and the clipboard."""

from __future__ import annotations

import asyncio
import base64
import io
import random
import struct

import numpy as np
import pytest
from PIL import Image

from src.gateway.guac import GuacError, InstructionParser, encode
from src.gateway.rdp import share, wire
from src.gateway.rdp.bitmap import Painter, pack, pack_row
from src.gateway.rdp.canvas import Canvas
from src.gateway.rdp.clipboard import Clipboard
from src.gateway.rdp.keys import Keyboard, Mouse
from tests.rdp_client import conference, connect_request, send, sign_in

RED, BLUE = (255, 0, 0, 255), (0, 0, 255, 255)


def _body(packet: bytes) -> bytes:
    return packet[4:]


def test_the_opening_messages_are_understood():
    assert wire.asked_for(_body(connect_request(3))) == 3
    old = bytes.fromhex("0ee000000000000100080000000000")
    assert wire.asked_for(old) == 0
    client = wire.read_connect(_body(conference(1366, 768, ("rdpsnd", "cliprdr"))))
    assert (client.width, client.height) == (1366, 768)
    assert client.channel("cliprdr") == 1005 and client.channel("rdpdr") is None
    channel, body = wire.from_client(wire.mcs(_body(sign_in("tenant.ticket-1"))))
    assert (channel, wire.read_user_name(body)) == (wire.IO_CHANNEL, "tenant.ticket-1")


def test_colour_depths_and_channels_that_cannot_be_served():
    for bad in (conference(800, 600, (), early=0), conference(800, 600, ("x",) * 32)):
        with pytest.raises(wire.WireError):
            wire.read_connect(_body(bad))


def test_nonsense_before_the_session_only_ever_ends_the_connection():
    rng = random.Random(7)  # noqa: S311
    good = [connect_request(), conference(800, 600, ("cliprdr",)), sign_in("t"), send(1005, b"a")]
    readers = (
        wire.asked_for,
        wire.read_connect,
        lambda p: wire.read_user_name(wire.from_client(wire.mcs(p))[1]),
        lambda p: share.share_message(wire.from_client(wire.mcs(p))[1]),
    )
    for _ in range(4000):
        packet = bytearray(_body(rng.choice(good)))
        for _ in range(rng.randrange(1, 6)):
            packet[rng.randrange(len(packet))] = rng.randrange(256)
        for read in readers:
            try:
                read(bytes(packet[: rng.randrange(1, len(packet) + 1)]))
            except (wire.WireError, TypeError) as exc:  # TypeError: from_client said "leaving"
                assert not isinstance(exc, TypeError) or "NoneType" in str(exc)


# ── Picture ──


def _unpack_row(packed: bytes, at: int, width: int) -> tuple[bytes, int]:
    out, last = bytearray(), 0
    while len(out) < width:
        control = packed[at]
        at += 1
        plain, run = control >> 4, control & 15
        if run in (1, 2):
            plain, run = 0, run * 16 + plain
        out += packed[at : at + plain]
        at += plain
        last = out[-1] if out else last
        out += bytes([last]) * run
    assert len(out) == width
    return bytes(out), at


def _unpack(data: bytes, height: int, width: int) -> np.ndarray:
    """As MS-RDPEGDI 3.1.9.2 describes it."""
    if data[0] == 0x20:
        return np.frombuffer(data[1:-1], np.uint8).reshape(3, height, width).transpose(1, 2, 0)
    assert data[0] == 0x30
    planes, at = np.zeros((3, height, width), np.uint8), 1
    for plane in planes:
        for y in range(height):
            row, at = _unpack_row(data, at, width)
            row = np.frombuffer(row, np.uint8).astype(int)
            plane[y] = (
                row if y == 0 else plane[y - 1] + np.where(row & 1, -(row + 1) // 2, row // 2)
            )
    assert at == len(data)
    return planes.transpose(1, 2, 0)


def test_rows_unpack_to_what_was_packed():
    rng = random.Random(3)  # noqa: S311
    for _ in range(5000):
        width, row = rng.choice([4, 12, 64]), b""
        while len(row) < width:
            row += bytes([rng.randrange(4)]) * rng.choice([1, 1, 2, 3, 5, 15, 17, 18, 33, 48, 50])
        packed = pack_row(row[:width])
        assert _unpack_row(packed, 0, width) == (row[:width], len(packed))


def test_blocks_unpack_to_what_was_packed():
    rng = np.random.default_rng(5)
    noise = rng.integers(0, 256, (32, 64, 3), np.uint8)
    text = np.full((32, 64, 3), 240, np.uint8)
    text[4:9, 3:50:4] = (10, 200, 90)
    slope = np.repeat(np.arange(64, dtype=np.uint8)[None, :, None] * 4, 32, 0).repeat(3, 2)
    for block in (noise, text, slope, text[:5, :12]):
        assert (_unpack(pack(block), *block.shape[:2]) == block).all()
    assert len(pack(text)) < text.size / 8


def test_only_what_changed_is_sent():
    painter, screen = Painter(), Image.new("RGB", (200, 100))
    first = painter.changes(screen)
    assert sum(t.width * t.height for t in first) == 200 * 100
    assert painter.changes(screen) == []
    screen.putpixel((130, 70), (1, 2, 3))
    [tile] = painter.changes(screen)
    assert (tile.left, tile.top, tile.width, tile.height) == (128, 64, 64, 32)
    painter.forget()
    assert len(painter.changes(screen)) == len(first)


def test_large_updates_are_split_into_messages_a_client_takes():
    tiles = Painter().changes(Image.effect_noise((640, 480), 90).convert("RGB"))
    data, at, count = share.bitmaps(tiles), 0, 0
    while at < len(data):
        size = int.from_bytes(data[at + 1 : at + 3], "big") & 0x7FFF
        assert data[at] == 0 and size < 16384
        at, count = at + size, count + 1
    assert at == len(data) and count > 10


def _draw(canvas: Canvas, *instructions: tuple) -> Image.Image:
    for i in InstructionParser().feed("".join(encode(*e) for e in instructions)):
        canvas.draw(i)
    return canvas.compose()


def _png(size: tuple[int, int], colour: tuple) -> str:
    out = io.BytesIO()
    Image.new("RGBA", size, colour).save(out, "PNG")
    return base64.b64encode(out.getvalue()).decode()


def test_guacds_drawing():
    canvas = Canvas(100, 80)
    screen = _draw(
        canvas,
        ("size", 0, 100, 80),
        ("img", 1, 14, 0, "image/png", 10, 10),
        ("blob", 1, _png((20, 20), RED)),
        ("end", 1),
        ("rect", -1, 0, 0, 8, 8),  # out of sight, it grows as needed
        ("cfill", 14, -1, *BLUE),
        ("copy", -1, 0, 0, 8, 8, 14, 0, 50, 50),
        ("copy", 0, 10, 10, 20, 20, 12, 0, 90, 70),  # partly beyond the edge
        ("size", 3, 5, 5),
        ("move", 3, 0, 30, 30, 1),
        ("rect", 3, 0, 0, 5, 5),
        ("cfill", 14, 3, *BLUE),
        ("cursor", 1, 2, -1, 0, 0, 8, 8),
    )
    look = {p: screen.getpixel(p) for p in ((15, 15), (55, 55), (95, 75), (32, 32), (70, 5))}
    red, blue = RED[:3], BLUE[:3]
    assert list(look.values()) == [red, blue, red, blue, (0, 0, 0)]
    assert (canvas.pointer.hot_x, canvas.pointer.image.size) == (1, (8, 8))
    assert _draw(canvas, ("dispose", 3)).getpixel((32, 32)) == (0, 0, 0)


def test_drawings_that_make_no_sense_end_the_session():
    for bad in (
        [("size", 0, 100000, 5)],
        [("copy", 0, "x", 0, 1, 1, 14, 0, 0, 0)],
        [("img", 1, 14, 0, "image/png", 0, 0), ("blob", 1, "AAAA"), ("end", 1)],
    ):
        with pytest.raises(GuacError):
            _draw(Canvas(64, 64), *bad)


# ── Keys ──


def _type(board: Keyboard, *codes: int) -> str:
    return "".join(board.key(c, extended=False, pressed=p) for c in codes for p in (True, False))


def test_keys_become_the_characters_of_a_us_keyboard():
    board = Keyboard()
    assert _type(board, 0x1E) == encode("key", 97, 1) + encode("key", 97, 0)
    board.key(0x2A, extended=False, pressed=True)
    assert encode("key", ord("A"), 1) in _type(board, 0x1E)
    assert encode("key", ord("@"), 1) in _type(board, 0x03)
    # Released as what it was pressed as, even if Shift changed in between.
    board.key(0x10, extended=False, pressed=True)
    board.key(0x2A, extended=False, pressed=False)
    assert board.key(0x10, extended=False, pressed=False) == encode("key", ord("Q"), 0)


def test_lock_keys():
    board = Keyboard()
    board.locks(num=False, caps=True)
    assert encode("key", ord("A"), 1) in _type(board, 0x1E)
    assert encode("key", ord("1"), 1) in _type(board, 0x02)
    assert encode("key", 0xFF50, 1) in _type(board, 0x47)
    _type(board, 0x3A, 0x45)
    assert encode("key", ord("a"), 1) in _type(board, 0x1E)
    assert encode("key", 0xFFB7, 1) in _type(board, 0x47)


def test_keys_held_while_the_window_lost_the_keyboard_are_released():
    board = Keyboard()
    board.key(0x38, extended=False, pressed=True)
    assert board.locks(num=True, caps=False) == encode("key", 0xFFE9, 0)


def test_what_pastes():
    board = Keyboard()
    assert not board.pastes(0x2F, extended=False)
    board.key(0x1D, extended=True, pressed=True)
    assert board.pastes(0x2F, extended=False) and not board.pastes(0x2E, extended=False)
    board.locks(num=True, caps=False)
    board.key(0x36, extended=False, pressed=True)
    assert board.pastes(0x52, extended=True) and not board.pastes(0x52, extended=False)


def test_mouse_buttons_and_wheel():
    mouse = Mouse()
    assert mouse.event(0x9000, 5, 6) == encode("mouse", 5, 6, 1)
    assert mouse.event(0x0800, 7, 8) == encode("mouse", 7, 8, 1)
    assert mouse.event(0xA000, 7, 8) == encode("mouse", 7, 8, 5)
    assert mouse.event(0x1000, 7, 8) == encode("mouse", 7, 8, 4)
    down = mouse.event(0x0388, 7, 8)
    assert down == encode("mouse", 7, 8, 20) + encode("mouse", 7, 8, 4)


# ── Clipboard ──


def _message(kind: int, body: bytes, flags: int = 0) -> wire.Cursor:
    message = struct.pack("<HHI", kind, flags, len(body)) + body
    return wire.Cursor(struct.pack("<II", len(message), 3) + message)


def _sent(packet: bytes) -> tuple[int, int, bytes]:
    message = packet[4 + 3 + 6 + 2 + 8 :]
    return (*struct.unpack_from("<HH", message), message[8:])


@pytest.mark.asyncio
async def test_a_text_is_asked_for_only_when_pasted():
    out: list[bytes] = []
    board = Clipboard(1005, out.append)
    assert await board.pasted() == "" and out == []
    board.received(_message(7, struct.pack("<HHHHII", 1, 0, 1, 12, 2, 2)))
    board.received(
        _message(
            2,
            struct.pack("<I", 49161)
            + "Data\0".encode("utf-16-le")
            + struct.pack("<I", 13)
            + b"\0\0",
        )
    )
    assert [_sent(p)[0] for p in out] == [3]  # it is told "understood", and nothing is fetched
    pasting = asyncio.create_task(board.pasted())
    await asyncio.sleep(0)
    assert _sent(out[-1]) == (4, 0, struct.pack("<I", 13))
    board.received(_message(5, "é€\0rest".encode("utf-16-le"), 1))
    blob = base64.b64encode("é€".encode()).decode()
    assert await pasting == (
        encode("clipboard", "0", "text/plain") + encode("blob", "0", blob) + encode("end", "0")
    )
    assert await board.pasted() == ""  # the target has it now


@pytest.mark.asyncio
async def test_a_text_from_the_target_is_offered_and_handed_over():
    out: list[bytes] = []
    board = Clipboard(1005, out.append)
    text = base64.b64encode(b"one\ntwo").decode()
    for e in (("clipboard", 4, "text/plain"), ("blob", 4, text), ("end", 4)):
        board.from_target(InstructionParser().feed(encode(*e))[0])
    kind, _, body = _sent(out[-1])
    assert (kind, body[:4]) == (2, struct.pack("<I", 13))
    board.received(_message(4, struct.pack("<I", 13)))
    assert _sent(out[-1]) == (5, 1, "one\r\ntwo\0".encode("utf-16-le"))
    board.received(_message(4, struct.pack("<I", 2)))
    assert _sent(out[-1])[:2] == (5, 2)


def test_a_ticket_is_good_only_where_it_was_given():
    from src.services.sessions.desktop_ticket_service import DesktopTicketService

    service = DesktopTicketService(*[None] * 6, trusted_proxies=["172.16.0.0/12"])
    same = service._same_place
    assert same("10.1.1.1", "10.1.1.1") and same("172.18.0.4", "172.18.0.1")
    assert not same("10.1.1.1", "10.1.1.2") and not same("172.18.0.4", "10.1.1.1")
    assert not same(None, "10.1.1.1")
