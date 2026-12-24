"""Enough of an RDP client to open a session and look at what comes back."""

from __future__ import annotations

import asyncio
import ssl
import struct

from src.gateway.rdp.wire import IO_CHANNEL, SHARE_ID, USER, Cursor, tpkt


def _x224(payload: bytes) -> bytes:
    return tpkt(b"\x02\xf0\x80" + payload)


def connect_request(asked: int = 3) -> bytes:
    body = b"Cookie: mstshash=x\r\n" + struct.pack("<BBHI", 1, 0, 8, asked)
    return tpkt(bytes([6 + len(body), 0xE0, 0, 0, 0, 0, 0]) + body)


def conference(width: int, height: int, channels: tuple[str, ...], early: int = 2) -> bytes:
    core = struct.pack("<IHH", 0x80004, width, height) + b"\0" * 132 + struct.pack("<H", early)
    core += b"\0" * 70
    network = struct.pack("<I", len(channels))
    network += b"".join(c.encode().ljust(8, b"\0") + b"\0\0\0\xc0" for c in channels)
    blocks = struct.pack("<HH", 0xC001, len(core) + 4) + core
    blocks += struct.pack("<HH", 0xC003, len(network) + 4) + network
    gcc = b"\0" * 10 + b"Duca" + struct.pack(">H", len(blocks) | 0x8000) + blocks
    body = b"\x04\x01\x01\x04\x01\x01\x01\x01\xff" + b"\x30\x00" * 3
    body += b"\x04\x82" + struct.pack(">H", len(gcc)) + gcc
    return _x224(b"\x7f\x65\x82" + struct.pack(">H", len(body)) + body)


def send(channel: int, payload: bytes) -> bytes:
    head = struct.pack(">BHHBH", 0x64, USER - 1001, channel, 0x70, len(payload) | 0x8000)
    return _x224(head + payload)


def data(kind: int, body: bytes) -> bytes:
    share = struct.pack("<IBBHBBH", SHARE_ID, 0, 1, len(body), kind, 0, 0) + body
    return send(IO_CHANNEL, struct.pack("<HHH", len(share) + 6, 0x17, USER) + share)


def sign_in(user: str) -> bytes:
    name = user.encode("utf-16-le")
    info = struct.pack("<IIHHHHH", 0, 0x10, 0, len(name), 0, 0, 0) + b"\0\0" + name + b"\0\0" * 4
    return send(IO_CHANNEL, struct.pack("<HH", 0x40, 0) + info)


class RdpClient:
    def __init__(self) -> None:
        self.tiles: list[tuple[int, int, int, int]] = []
        self.size = (0, 0)

    async def open(self, port: int, user: str, *, width: int = 1024, height: int = 768):
        self.reader, self.writer = await asyncio.open_connection("127.0.0.1", port)
        await self.write(connect_request())
        assert (await self._packet())[7] == 2, "TLS refused"
        context = ssl.create_default_context()
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        await self.writer.start_tls(context)
        await self.write(conference(width, height, ("rdpdr", "cliprdr")))
        assert (await self._packet())[3:5] == b"\x7f\x66"
        await self.write(_x224(b"\x04\x01\0\x01\0"), _x224(b"\x28"))
        assert (await self._packet())[3] == 0x2E
        for channel in (USER, IO_CHANNEL, 1004, 1005):
            await self.write(_x224(b"\x38" + struct.pack(">HH", USER - 1001, channel)))
            assert (await self._packet())[3] == 0x3E
        await self.write(sign_in(user))
        await self._packet()  # no licence needed
        demand = await self._packet()
        caps = demand.index(struct.pack("<HHHHHH", 2, 28, 32, 1, 1, 1))
        self.size = struct.unpack_from("<HH", demand, caps + 12)
        confirm = struct.pack("<IHHH", SHARE_ID, 1002, 4, 4) + b"PAMX" + struct.pack("<HH", 0, 0)
        await self.write(
            send(IO_CHANNEL, struct.pack("<HHH", len(confirm) + 6, 0x13, USER) + confirm),
            data(31, struct.pack("<HH", 1, USER)),
            data(20, struct.pack("<HHI", 4, 0, 0)),
            data(20, struct.pack("<HHI", 1, 0, 0)),
            data(39, struct.pack("<HHHH", 0, 0, 3, 50)),
        )
        return self

    async def write(self, *packets: bytes) -> None:
        self.writer.write(b"".join(packets))
        await self.writer.drain()

    async def _packet(self) -> bytes:
        head = await self.reader.readexactly(4)
        assert head[0] == 3
        return await self.reader.readexactly(int.from_bytes(head[2:], "big") - 4)

    async def key(self, code: int) -> None:
        await self.write(bytes([2 << 2, 6, 0, code, 1, code]))

    async def picture(self, seconds: float = 10) -> list[tuple[int, int, int, int]]:
        """Reads until something is drawn: left, top, width, height of its tiles."""
        async with asyncio.timeout(seconds):
            while True:
                first = (await self.reader.readexactly(1))[0]
                if first == 3:
                    size = int.from_bytes((await self.reader.readexactly(3))[1:], "big")
                    await self.reader.readexactly(size - 4)
                    continue
                size = int.from_bytes(await self.reader.readexactly(2), "big") & 0x7FFF
                update = Cursor(await self.reader.readexactly(size - 3))
                if update.u8() != 1:
                    continue
                update.take(4)
                tiles = []
                for _ in range(update.u16()):
                    left, top, _, _, width, height = (update.u16() for _ in range(6))
                    update.take(4)
                    update.take(update.u16())
                    tiles.append((left, top, width, height))
                return tiles

    async def ended(self, seconds: float = 25) -> bool:
        async with asyncio.timeout(seconds):
            while await self.reader.read(65536):
                pass
        return True

    def close(self) -> None:
        self.writer.close()
