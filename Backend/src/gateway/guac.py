"""The Guacamole wire format and guacd's handshake.

An instruction is ``LENGTH.VALUE,LENGTH.VALUE,...;`` with lengths in Unicode characters; the
first value is its name. guacd draws the remote desktop as a stream of them.
"""

from __future__ import annotations

import asyncio
import codecs
from dataclasses import dataclass

# guacd sends at most 8 KiB per instruction; anything near this is not Guacamole.
MAX_INSTRUCTION = 65536
_READ = 65536
_VERSION = "VERSION_1_1_0"
MESSAGE = 0x504D  # a "msg" instruction with this code is from an administrator of PAMX


class GuacError(Exception):
    """The other side does not speak the protocol, or guacd is not there."""


@dataclass(frozen=True)
class Instruction:
    opcode: str
    args: tuple[str, ...]
    raw: str


def encode(*elements: object) -> str:
    return ",".join(f"{len(str(e))}.{e}" for e in elements) + ";"


class InstructionParser:
    def __init__(self) -> None:
        self._buffer = ""

    def feed(self, text: str) -> list[Instruction]:
        """The instructions completed by ``text``; a partial one waits for the rest."""
        self._buffer += text
        found: list[Instruction] = []
        start = 0
        while (parsed := self._one(start)) is not None:
            instruction, start = parsed
            found.append(instruction)
        self._buffer = self._buffer[start:]
        if len(self._buffer) > MAX_INSTRUCTION:
            raise GuacError("instruction too long")
        return found

    def _one(self, start: int) -> tuple[Instruction, int] | None:
        buffer, elements, at = self._buffer, [], start
        while True:
            dot = buffer.find(".", at, at + 6)
            digits = buffer[at : dot if dot >= 0 else at + 6]
            if digits and not (digits.isascii() and digits.isdigit()):
                raise GuacError("malformed instruction")
            if dot < 0:
                if len(digits) == 6:
                    raise GuacError("malformed instruction")
                return None
            if not digits:
                raise GuacError("malformed instruction")
            end = dot + 1 + int(digits)
            if end >= len(buffer):
                return None
            elements.append(buffer[dot + 1 : end])
            at = end + 1
            if buffer[end] == ";":
                return Instruction(elements[0], tuple(elements[1:]), buffer[start:at]), at
            if buffer[end] != ",":
                raise GuacError("malformed instruction")


class GuacdConnection:
    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._reader = reader
        self._writer = writer
        self._parser = InstructionParser()
        self._decoder = codecs.getincrementaldecoder("utf-8")()
        self._early: list[Instruction] = []

    @classmethod
    async def open(
        cls,
        host: str,
        port: int,
        *,
        protocol: str,
        params: dict[str, str],
        size: tuple[int, int, int],
        wait_seconds: float,
    ) -> GuacdConnection:
        """Connected, with the remote session starting. ``params`` holds the credential: it
        goes to guacd only and is never part of what ``read`` returns."""
        writer = None
        try:
            async with asyncio.timeout(wait_seconds):
                reader, writer = await asyncio.open_connection(host, port)
                conn = cls(reader, writer)
                await conn._handshake(protocol, params, size)
                return conn
        except (OSError, TimeoutError, UnicodeDecodeError) as exc:
            if writer is not None:
                writer.close()
            raise GuacError("the remote desktop service is not available") from exc
        except GuacError:
            writer.close()
            raise

    async def _handshake(
        self, protocol: str, params: dict[str, str], size: tuple[int, int, int]
    ) -> None:
        await self.write(encode("select", protocol))
        names = (await self._expect("args")).args
        if unknown := set(params) - set(names):
            # An older guacd would ignore the certificate pin or a restriction in silence.
            raise GuacError(f"the remote desktop service does not know {', '.join(unknown)}")
        await self.write(
            encode("size", *size)
            + encode("audio")
            + encode("video")
            + encode("image", "image/png", "image/jpeg", "image/webp")
            + encode(
                "connect",
                *(_VERSION if n.startswith("VERSION_") else params.get(n, "") for n in names),
            )
        )
        await self._expect("ready")

    async def _expect(self, opcode: str) -> Instruction:
        while not self._early:
            got = await self.read()
            if not got:
                raise GuacError("the remote desktop service closed the connection")
            self._early = got
        first = self._early.pop(0)
        if first.opcode != opcode:
            raise GuacError(f"the remote desktop service sent {first.opcode[:40]}, not {opcode}")
        return first

    async def read(self) -> list[Instruction]:
        """The next instructions; empty once guacd has closed the connection."""
        if self._early:
            early, self._early = self._early, []
            return early
        while data := await self._reader.read(_READ):
            if found := self._parser.feed(self._decoder.decode(data)):
                return found
        return []

    async def write(self, text: str) -> None:
        self._writer.write(text.encode())
        await self._writer.drain()

    def close(self) -> None:
        self._writer.close()
