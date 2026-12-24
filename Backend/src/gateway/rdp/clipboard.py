"""Texts on the clipboard of an RDP client (MS-RDPECLIP), and nothing but texts.

The client only says that it holds a text; the text itself is asked for when the person
pastes, so what they copy for other purposes never leaves their computer.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import struct
from collections.abc import Callable

from src.gateway.guac import Instruction, encode
from src.gateway.rdp.wire import Cursor, to_client
from src.gateway.transfers import decode

CHANNEL = "cliprdr"
_READY, _FORMATS, _FORMATS_ANSWER, _ASK, _ANSWER, _CAPABILITIES = 1, 2, 3, 4, 5, 7
_OK, _FAILED = 1, 2
_LONG_NAMES = 2
_TEXT = 13  # CF_UNICODETEXT
_CHUNK = 1600
_FIRST, _LAST, _SHOW = 1, 2, 0x10
_MAX_MESSAGE = 1_100_000  # beyond what may cross, so that is refused where it is counted
_MAX_TEXT = 262_144
_BLOB = 6000
_ANSWER_SECONDS = 3
_STREAM = "0"


def _message(kind: int, flags: int, body: bytes = b"") -> bytes:
    return struct.pack("<HHI", kind, flags, len(body)) + body


class Clipboard:
    def __init__(self, channel: int, write: Callable[[bytes], None]) -> None:
        self.channel = channel
        self._write = write
        self._long_names = False
        self._parts = bytearray()
        self._too_large = False
        self._newer = False  # the person's computer holds a text the target has not got
        self._asked: asyncio.Future[bytes | None] | None = None
        self._incoming: dict[str, bytearray] = {}
        self._copied = ""

    def _send(self, message: bytes) -> None:
        for at in range(0, len(message), _CHUNK):
            part = message[at : at + _CHUNK]
            flags = _SHOW | (0 if at else _FIRST) | (_LAST if at + _CHUNK >= len(message) else 0)
            self._write(to_client(self.channel, struct.pack("<II", len(message), flags) + part))

    def start(self) -> None:
        general = struct.pack("<HHHHII", 1, 0, 1, 12, 2, _LONG_NAMES)
        self._send(_message(_CAPABILITIES, 0, general))
        self._send(_message(_READY, 0))

    # ── From the person's computer ──

    def received(self, chunk: Cursor) -> None:
        chunk.u32()
        flags = chunk.u32()
        if flags & _FIRST:
            self._parts.clear()
            self._too_large = False
        self._too_large |= len(self._parts) + chunk.left > _MAX_MESSAGE
        if not self._too_large:
            self._parts += chunk.rest()
        if flags & _LAST:
            if self._too_large:
                self._answered(None)
            else:
                self._handle(Cursor(bytes(self._parts)))
            self._parts.clear()

    def _handle(self, message: Cursor) -> None:
        kind, flags = message.u16(), message.u16()
        body = Cursor(message.take(message.u32()))
        if kind == _CAPABILITIES:
            body.take(12)
            self._long_names = bool(body.u32() & _LONG_NAMES)
        elif kind == _FORMATS:
            self._newer = self._has_text(body)
            self._send(_message(_FORMATS_ANSWER, _OK))
        elif kind == _ASK:
            self._answer(body.u32())
        elif kind == _ANSWER:
            self._answered(body.rest() if flags & _OK else None)

    def _has_text(self, formats: Cursor) -> bool:
        while formats.left >= 4:
            if formats.u32() == _TEXT:
                return True
            if not self._long_names:
                formats.take(min(32, formats.left))
                continue
            while formats.left >= 2 and formats.u16():
                pass
        return False

    def _answered(self, data: bytes | None) -> None:
        if self._asked is not None and not self._asked.done():
            self._asked.set_result(data)

    async def pasted(self) -> str:
        """The person's text as clipboard instructions, if the target may not have it yet."""
        if not self._newer:
            return ""
        self._asked = asyncio.get_running_loop().create_future()
        self._send(_message(_ASK, 0, struct.pack("<I", _TEXT)))
        data = None
        with contextlib.suppress(TimeoutError):
            data = await asyncio.wait_for(self._asked, _ANSWER_SECONDS)
        self._asked = None
        if data is None:
            return ""
        self._newer = False
        text = data.decode("utf-16-le", "replace").partition("\0")[0].encode()
        if not text:
            return ""
        blobs = [text[i : i + _BLOB] for i in range(0, len(text), _BLOB)]
        return (
            encode("clipboard", _STREAM, "text/plain")
            + "".join(encode("blob", _STREAM, base64.b64encode(b).decode()) for b in blobs)
            + encode("end", _STREAM)
        )

    # ── From the target ──

    def from_target(self, instruction: Instruction) -> None:
        name, args = instruction.opcode, instruction.args
        if name == "clipboard" and len(args) > 1:
            if args[1].startswith("text/plain"):
                self._incoming = {args[0]: bytearray()}
        elif args and (text := self._incoming.get(args[0])) is not None:
            if name == "blob" and len(args) > 1:
                text += decode(args[1])
                if len(text) > _MAX_TEXT:
                    self._incoming.clear()
            elif name == "end":
                self._incoming.clear()
                self._copied = text.decode("utf-8", "replace")
                self._newer = False
                name = b"\0\0" if self._long_names else b"\0" * 32
                self._send(_message(_FORMATS, 0, struct.pack("<I", _TEXT) + name))

    def _answer(self, wanted: int) -> None:
        if wanted != _TEXT or not self._copied:
            self._send(_message(_ANSWER, _FAILED))
            return
        text = self._copied.replace("\r\n", "\n").replace("\n", "\r\n") + "\0"
        self._send(_message(_ANSWER, _OK, text.encode("utf-16-le")))
