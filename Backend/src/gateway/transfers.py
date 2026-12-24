"""Clipboard texts of a remote desktop: let through where the folder allows it, and measured.

Every such stream is followed from its opening to its end, in both directions. One that is not
allowed goes no further than here (guacd is told the same). Texts are never recorded, and get
no hash in the audit trail: they may be passwords. Files: file_transfers.py.
"""

from __future__ import annotations

import base64
import binascii
from dataclasses import dataclass

from src.core.enums import Transfer
from src.gateway.guac import Instruction, encode

_MAX_BYTES = 262_144  # what guacd keeps
TOO_LARGE = 0x030D
_FIRST_ERROR = 0x0100
_MAX_STREAMS = 64  # as many as guacd keeps
# Streams that belong to the picture; guacd reuses the numbers of closed ones.
_PICTURE = frozenset({"img", "video", "audio", "pipe", "argv"})
# Files are the gateway's own business: nothing about them is taken from guacd.
_NEVER = frozenset({"file", "body", "filesystem", "undefine"})


@dataclass(frozen=True)
class Crossed:
    action: str
    name: str | None
    size: int
    sha256: str | None
    completed: bool


def decode(blob: str) -> bytes:
    try:
        return base64.b64decode(blob)
    except (binascii.Error, ValueError):
        return b""


def failed(args: tuple[str, ...]) -> bool:
    """Whether an ``ack`` says no."""
    return len(args) > 2 and args[2].isdigit() and int(args[2]) >= _FIRST_ERROR


@dataclass
class _Stream:
    action: str
    forwarded: bool
    size: int = 0
    reported: bool = False


class ClipboardTransfers:
    def __init__(self, allowed: frozenset[str]) -> None:
        self.allowed = allowed
        self._in: dict[str, _Stream] = {}  # opened by the browser
        self._out: dict[str, _Stream] = {}  # opened by guacd
        self._done: list[Crossed] = []

    def crossed(self) -> list[Crossed]:
        """What ended since the last call."""
        done, self._done = self._done, []
        return done

    def close(self) -> None:
        """The session is over: whatever was still going did not complete."""
        for stream in (*self._in.values(), *self._out.values()):
            self._report(stream, completed=False)
        self._in.clear()
        self._out.clear()

    def _report(self, stream: _Stream, *, completed: bool) -> None:
        if stream.forwarded and not stream.reported:
            stream.reported = True
            self._done.append(Crossed(stream.action, None, stream.size, None, completed))

    def _open(self, streams: dict[str, _Stream], index: str, action: Transfer) -> bool:
        if (before := streams.pop(index, None)) is not None:
            self._report(before, completed=False)
        if len(streams) >= _MAX_STREAMS:
            return False
        streams[index] = _Stream(action, forwarded=action in self.allowed)
        return streams[index].forwarded

    def from_user(self, instruction: Instruction) -> tuple[str, str]:
        """(what goes to guacd, what the browser is answered)."""
        name, args, raw = instruction.opcode, instruction.args, instruction.raw
        if name == "clipboard" and len(args) == 2:
            return (raw if self._open(self._in, args[0], Transfer.PASTE) else ""), ""
        stream = self._in.get(args[0]) if args else None
        if name == "end" and stream is not None:
            del self._in[args[0]]
        if stream is None or not stream.forwarded or stream.reported:
            return "", ""
        if name == "end":
            self._report(stream, completed=True)
            return raw, ""
        if name != "blob" or len(args) != 2:
            return "", ""
        stream.size += len(decode(args[1]))
        if stream.size > _MAX_BYTES:
            self._report(stream, completed=False)
            return encode("end", args[0]), encode("ack", args[0], "Too large", TOO_LARGE)
        return raw, ""

    def from_target(self, instruction: Instruction) -> tuple[bool, bool]:
        """(whether the browser gets it, whether the recording does)."""
        name, args = instruction.opcode, instruction.args
        if name in _PICTURE and args:
            self._out.pop(args[0], None)
            return True, True
        if name == "clipboard" and args:
            return self._open(self._out, args[0], Transfer.COPY), False
        if name in _NEVER:
            return False, False
        if name == "ack":
            return True, False
        if name in ("blob", "end") and args and (stream := self._out.get(args[0])) is not None:
            if name == "end":
                self._report(stream, completed=True)
                del self._out[args[0]]
            elif len(args) == 2:
                stream.size += len(decode(args[1]))
            return stream.forwarded, False
        return True, True
