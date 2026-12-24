"""Whole RDP messages from and to one client."""

from __future__ import annotations

import asyncio

from src.gateway.rdp.wire import MAX_PACKET, WireError


class RdpStream:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader = reader
        self._writer = writer

    async def receive(self) -> tuple[bool, bytes]:
        """(whether it is a fast-path input message, the message). Without its outer envelope
        unless it is fast-path."""
        head = await self._reader.readexactly(2)
        if head[0] == 3:
            size = int.from_bytes(await self._reader.readexactly(2), "big") - 4
            if not 0 < size <= MAX_PACKET:
                raise WireError("bad length")
            return False, await self._reader.readexactly(size)
        if head[0] & 3:
            raise WireError("not an RDP message")
        size = head[1]
        if size & 0x80:
            more = await self._reader.readexactly(1)
            size, head = (size & 0x7F) << 8 | more[0], head + more
        if size <= len(head):
            raise WireError("bad length")
        return True, head + await self._reader.readexactly(size - len(head))

    async def packet(self) -> bytes:
        fast, packet = await self.receive()
        if fast:
            raise WireError("input before the session")
        return packet

    def write(self, data: bytes) -> None:
        self._writer.write(data)

    async def send(self, data: bytes) -> None:
        if data:
            self._writer.write(data)
            await self._writer.drain()
