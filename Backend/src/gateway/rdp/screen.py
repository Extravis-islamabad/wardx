"""An RDP client in the place of a browser.

A desktop session (src/gateway/desktop.py) talks Guacamole to a WebSocket. ``RdpScreen`` looks
like that WebSocket: what guacd draws goes to the client as RDP pictures, and its keys, mouse
and clipboard come back as Guacamole instructions. Recording, limits, the kill switch and the
folder's transfer rules therefore apply here exactly as in the browser.
"""

from __future__ import annotations

import asyncio
import contextlib
import textwrap
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont
from starlette.websockets import WebSocketDisconnect, WebSocketState

from src.core.enums import Transfer
from src.gateway.guac import MESSAGE, GuacError, Instruction, InstructionParser, encode
from src.gateway.rdp import share, wire
from src.gateway.rdp.bitmap import Painter
from src.gateway.rdp.canvas import Canvas, PointerImage
from src.gateway.rdp.clipboard import Clipboard
from src.gateway.rdp.keys import Keyboard, Mouse, character
from src.gateway.rdp.stream import RdpStream

_KEEP_ALIVE_SECONDS = 5  # guacd gives up on a user silent for 15
_WAITING_EVENTS = 1000
_MESSAGE_SECONDS = 15
_SMALL, _LARGE = 32, 96
_STRIP_SECONDS = 15
_BY_ADMINISTRATOR, _BY_USER = 0x01, 0x0C  # to the client; the reason itself is on the screen
_NORMAL_END = "Session ended"


def _pointer(image: PointerImage, limit: int) -> bytes:
    """The pointer for the client, made smaller if it cannot show it as it is."""
    picture, x, y = image.image, image.hot_x, image.hot_y
    box = picture.getbbox()
    if box is None:
        return share.no_pointer()
    if box[2] > limit or box[3] > limit:
        factor = limit / max(box[2], box[3])
        size = max(int(picture.width * factor), 1), max(int(picture.height * factor), 1)
        picture, x, y = picture.resize(size), int(x * factor), int(y * factor)
    picture = picture.crop((0, 0, limit, limit))
    pixels = picture.transpose(Image.Transpose.FLIP_TOP_BOTTOM).tobytes("raw", "BGRA")
    x, y = (min(max(v, 0), limit - 1) for v in (x, y))
    return share.pointer(x, y, limit, limit, pixels)


def _notice(size: tuple[int, int], text: str) -> Image.Image:
    image = Image.new("RGB", size, (28, 16, 56))
    font = ImageFont.load_default(size=22)
    lines = "\n".join(textwrap.wrap(text[:500], max(size[0] // 14, 20)))
    draw = ImageDraw.Draw(image)
    centre = (size[0] // 2, size[1] // 2)
    draw.multiline_text(centre, lines, (255, 255, 255), font, "mm", spacing=10, align="center")
    return image


@dataclass(frozen=True)
class _Paste:
    """A key that makes the target paste: the person's text has to be there first."""

    key: str


class RdpScreen:
    def __init__(
        self,
        stream: RdpStream,
        size: tuple[int, int],
        *,
        clipboard_channel: int | None,
        large_pointers: bool,
    ) -> None:
        self.client_state = WebSocketState.CONNECTED
        self.size = size
        self.transfers: frozenset[str] = frozenset()  # what the folder allows, once known
        self._stream = stream
        self._canvas = Canvas(*size)
        self._painter = Painter()
        self._parser = InstructionParser()
        self._pointer_limit = _LARGE if large_pointers else _SMALL
        self._keyboard, self._mouse = Keyboard(), Mouse()
        self._events: asyncio.Queue[str | _Paste] = asyncio.Queue(_WAITING_EVENTS)
        self._hidden = False
        self._drawing = asyncio.Lock()
        self._notice_shown = False
        self._strip: Image.Image | None = None
        self._over: asyncio.Task | None = None
        self._clipboard: Clipboard | None = None
        if clipboard_channel is not None:
            self._clipboard = Clipboard(clipboard_channel, stream.write)
        self._reader = asyncio.create_task(self._read())

    # ── As the session sees it ──

    async def send_text(self, text: str) -> None:
        found = self._parser.feed(text)
        for instruction in found:
            if instruction.opcode == "error" and instruction.args:
                await self._say(instruction.args[0])
                return
            if instruction.opcode == "msg" and instruction.args[:1] == (str(MESSAGE),):
                self._over = asyncio.create_task(self._show_over(instruction.args[1]))
            if self._clipboard is not None:
                self._clipboard.from_target(instruction)
        syncs = [i.args[0] for i in found if i.opcode == "sync" and i.args]
        await self._paint(found, show=bool(syncs))
        for timestamp in syncs:
            # Only now does guacd go on: a slow line gets fewer pictures, not late ones.
            await self._events.put(encode("sync", timestamp))

    async def receive_text(self) -> str:
        waiting = asyncio.ensure_future(self._events.get())
        try:
            await asyncio.wait(
                {waiting, self._reader},
                timeout=_KEEP_ALIVE_SECONDS,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if waiting.done():
                event = waiting.result()
                if isinstance(event, _Paste):
                    return await self._clipboard.pasted() + event.key
                return event
            if self._reader.done():
                raise WebSocketDisconnect
            return encode("nop")
        finally:
            waiting.cancel()

    async def close(self) -> None:
        """Nothing yet: a notice stays on the screen until ``finish``."""

    async def finish(self) -> None:
        """Leaves a notice to be read, then ends the connection."""
        if self._notice_shown and not self._reader.done():
            await asyncio.wait({self._reader}, timeout=_MESSAGE_SECONDS)
        self.client_state = WebSocketState.DISCONNECTED
        if self._over is not None:
            self._over.cancel()
        if not self._reader.done():
            self._reader.cancel()
            code = _BY_ADMINISTRATOR if self._notice_shown else _BY_USER
            await self._stream.send(share.ended(code) + wire.goodbye())
        await asyncio.gather(self._reader, return_exceptions=True)

    async def _say(self, reason: str) -> None:
        if reason == _NORMAL_END:
            return
        self._notice_shown = True
        # A painter of its own: the other one may still be at work in its thread.
        tiles = Painter().changes(_notice(self.size, reason))
        await self._stream.send(share.bitmaps(tiles))

    async def _show_over(self, text: str) -> None:
        """A strip over the picture for a while; the next one replaces it."""
        text = f"Message from {text}"
        lines = len(text) // max(self.size[0] // 16, 20) + 1
        strip = _notice((self.size[0], min(40 + lines * 34, self.size[1])), text)
        with contextlib.suppress(OSError):
            self._strip = strip
            await self._paint([], show=True, anew=True)
            await asyncio.sleep(_STRIP_SECONDS)
            if self._strip is strip:
                self._strip = None
                await self._paint([], show=True, anew=True)

    # ── Drawing ──

    async def _paint(self, found: list[Instruction], *, show: bool, anew: bool = False) -> None:
        async with self._drawing:
            await self._stream.send(await asyncio.to_thread(self._draw, found, show, anew))

    def _draw(self, found: list[Instruction], show: bool, anew: bool) -> bytes:
        canvas, out = self._canvas, b""
        for instruction in found:
            canvas.draw(instruction)
        if anew:
            self._painter.forget()
        if anew or (show and canvas.changed and not self._hidden):
            picture = canvas.compose()
            if self._strip is not None:
                picture = picture.copy()
                picture.paste(self._strip, (0, 0))
            out = share.bitmaps(self._painter.changes(picture))
        if canvas.pointer is not None:
            out += _pointer(canvas.pointer, self._pointer_limit)
            canvas.pointer = None
        return out

    # ── From the client ──

    async def _read(self) -> None:
        """Ends when the client leaves or sends what it should not."""
        with contextlib.suppress(OSError, EOFError, wire.WireError, GuacError):
            if self._clipboard is not None:
                self._clipboard.start()
            while True:
                fast, packet = await self._stream.receive()
                if fast:
                    await self._fast_input(packet)
                    continue
                sent = wire.from_client(wire.mcs(packet))
                if sent is None:
                    return
                channel, body = sent
                if channel == wire.IO_CHANNEL:
                    await self._shared(body)
                elif self._clipboard is not None and channel == self._clipboard.channel:
                    self._clipboard.received(body)

    async def _shared(self, body: wire.Cursor) -> None:
        _, kind, data = share.share_message(body)
        if kind == share.INPUT:
            count = data.u16()
            data.u16()
            for _ in range(count):
                data.u32()
                await self._slow_event(data.u16(), data.u16(), data.u16(), data.u16())
        elif kind == share.SUPPRESS_OUTPUT:
            self._hidden = data.u8() == 0
            if not self._hidden:
                await self._paint([], show=True, anew=True)
        elif kind == share.REFRESH:
            await self._paint([], show=True, anew=True)
        elif answer := share.answer(kind, data):
            await self._stream.send(answer)

    async def _slow_event(self, kind: int, first: int, second: int, third: int) -> None:
        if kind == 0:
            await self._put(self._locks(second))
        elif kind == 4:
            await self._key(second, extended=bool(first & 0x100), pressed=not first & 0x8000)
        elif kind == 5:
            await self._put(character(second, pressed=not first & 0x8000))
        elif kind == 0x8001:
            await self._put(self._mouse.event(first, second, third))

    async def _fast_input(self, packet: bytes) -> None:
        """MS-RDPBCGR 2.2.8.1.2: many small events, without the usual envelopes."""
        cursor = wire.Cursor(packet)
        count = cursor.u8() >> 2 & 0x0F
        cursor.per_length()
        if count == 0:
            count = cursor.u8()
        for _ in range(count):
            head = cursor.u8()
            kind, flags = head >> 5, head & 0x1F
            if kind == 0:
                await self._key(cursor.u8(), extended=bool(flags & 2), pressed=not flags & 1)
            elif kind in (1, 2):
                event = cursor.u16(), cursor.u16(), cursor.u16()
                if kind == 1:
                    await self._put(self._mouse.event(*event))
            elif kind == 3:
                await self._put(self._locks(flags))
            elif kind == 4:
                await self._put(character(cursor.u16(), pressed=not flags & 1))
            elif kind == 6:
                cursor.u32()
            else:
                raise wire.WireError("unknown input")

    def _locks(self, flags: int) -> str:
        return self._keyboard.locks(num=bool(flags & 2), caps=bool(flags & 4))

    async def _key(self, code: int, *, extended: bool, pressed: bool) -> None:
        pastes = (
            pressed
            and self._clipboard is not None
            and Transfer.PASTE in self.transfers
            and self._keyboard.pastes(code, extended=extended)
        )
        instructions = self._keyboard.key(code, extended=extended, pressed=pressed)
        await self._put(_Paste(instructions) if pastes else instructions)

    async def _put(self, instructions: str | _Paste) -> None:
        if instructions:
            await self._events.put(instructions)
