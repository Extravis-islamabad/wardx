"""Files to and from a remote desktop, by way of the drive it sees (shared_folder.py).

The gateway reads and writes that drive itself and speaks to the browser in Guacamole's file
instructions; guacd only shows the drive to the target. So each file is measured and hashed
where it passes, and nothing depends on what guacd makes of it.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO

import structlog

from src.core.enums import Transfer
from src.gateway.guac import Instruction, encode
from src.gateway.transfers import TOO_LARGE, Crossed, decode, failed

logger = structlog.get_logger(__name__)

FILES = frozenset({Transfer.UPLOAD, Transfer.DOWNLOAD})
_LISTING = "application/vnd.glyptodon.guacamole.stream-index+json"
_FILE = "application/octet-stream"
_OBJECT = "0"
# Numbers for our own streams to the browser, far above any guacd hands out.
_FIRST_STREAM = 1_000_000
_CHUNK = 6048
_IN_FLIGHT = 16  # pieces under way before the browser has to confirm one
_MAX_ENTRIES = 2000
_MAX_OPEN = 16
_NAME_LENGTH = 200
_NOT_FOUND, _REFUSED, _SERVER_ERROR = 0x0204, 0x0303, 0x0200
_FORBIDDEN = set('<>:"/\\|?*')
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


def _file_name(name: str) -> str:
    """A name Windows accepts, in the drive's top folder."""
    clean = "".join("_" if c in _FORBIDDEN or not c.isprintable() else c for c in name)
    return clean[-_NAME_LENGTH:].strip(" .") or "file"


def _blob(index: str, data: bytes) -> str:
    return encode("blob", index, base64.b64encode(data).decode())


@dataclass
class _File:
    action: str
    name: str
    stream: BinaryIO
    path: Path
    size: int = 0
    digest: hashlib._Hash = field(default_factory=hashlib.sha256)
    in_flight: int = 0
    ended: bool = False

    def passed(self, data: bytes) -> None:
        self.size += len(data)
        self.digest.update(data)


class FileTransfers:
    def __init__(self, folder: Path, allowed: frozenset[str], max_bytes: int, label: str) -> None:
        self._root = folder.resolve()
        self.allowed = allowed
        self._max = max_bytes
        self._label = label
        self._in: dict[str, _File] = {}
        self._out: dict[str, _File] = {}
        self._next = _FIRST_STREAM
        self._done: list[Crossed] = []

    def greeting(self) -> str:
        return encode("filesystem", _OBJECT, self._label)

    def crossed(self) -> list[Crossed]:
        """What ended since the last call."""
        done, self._done = self._done, []
        return done

    def close(self) -> None:
        for open_files in (self._in, self._out):
            for index in list(open_files):
                self._finish(open_files, index, completed=False)

    def handle(self, instruction: Instruction) -> str | None:
        """What the browser is answered; None for an instruction that is not about files."""
        name, args = instruction.opcode, instruction.args
        try:
            if name == "file":
                return self._start_upload(args) if len(args) == 3 else ""
            if name == "put":
                return ""
            if name == "get":
                return self._open(args[1]) if len(args) == 2 else ""
            if name in ("blob", "end") and args and args[0] in self._in:
                return self._received(args[0], args[1:] if name == "blob" else None)
            if name == "ack" and args and args[0].isdigit() and int(args[0]) >= _FIRST_STREAM:
                return self._confirmed(args)
        except OSError as exc:
            logger.warning("desktop_file_failed", error=str(exc))
            return ""
        return None

    def _finish(self, open_files: dict[str, _File], index: str, *, completed: bool) -> None:
        file = open_files.pop(index)
        file.stream.close()
        if file.action == Transfer.UPLOAD and not completed:
            file.path.unlink(missing_ok=True)
        self._done.append(
            Crossed(file.action, file.name, file.size, file.digest.hexdigest(), completed)
        )

    # ── Into the desktop ──

    def _start_upload(self, args: tuple[str, ...]) -> str:
        index, _, name = args
        if index in self._in:
            self._finish(self._in, index, completed=False)
        if Transfer.UPLOAD not in self.allowed or len(self._in) >= _MAX_OPEN:
            return encode("ack", index, "Not allowed", _REFUSED)
        path = self._root / _file_name(name)
        try:
            # Overwrites a file of that name, as copying onto a drive does.
            flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | _NOFOLLOW | getattr(os, "O_BINARY", 0)
            stream = os.fdopen(os.open(path, flags, 0o600), "wb")
        except OSError as exc:
            logger.warning("desktop_file_failed", error=str(exc))
            return encode("ack", index, "Could not be written", _SERVER_ERROR)
        self._in[index] = _File(Transfer.UPLOAD, path.name, stream, path)
        return encode("ack", index, "Ready", 0)

    def _received(self, index: str, blob: tuple[str, ...] | None) -> str:
        if blob is None:
            self._finish(self._in, index, completed=True)
            return ""
        file, data = self._in[index], decode(blob[0]) if blob else b""
        if file.size + len(data) > self._max:
            self._finish(self._in, index, completed=False)
            return encode("ack", index, "Too large", TOO_LARGE)
        try:
            file.stream.write(data)
        except OSError:
            self._finish(self._in, index, completed=False)
            return encode("ack", index, "Could not be written", _SERVER_ERROR)
        file.passed(data)
        return encode("ack", index, "OK", 0)

    # ── Out of it ──

    def _open(self, name: str) -> str:
        parts = [p for p in name.split("/") if p]
        path = self._root.joinpath(*parts) if ".." not in parts else None
        if path is None or "\0" in name or not path.resolve().is_relative_to(self._root):
            return ""
        if path.is_dir():
            return self._listing(name, path, parts)
        if Transfer.DOWNLOAD not in self.allowed or len(self._out) >= _MAX_OPEN:
            return ""
        if not path.is_file():
            return ""
        flags = os.O_RDONLY | _NOFOLLOW | getattr(os, "O_BINARY", 0)
        stream = os.fdopen(os.open(path, flags), "rb")
        index = self._number()
        self._out[index] = _File(Transfer.DOWNLOAD, "/".join(parts), stream, path)
        return encode("body", _OBJECT, index, _FILE, name)

    def _number(self) -> str:
        self._next += 1
        return str(self._next)

    def _listing(self, name: str, path: Path, parts: list[str]) -> str:
        found: dict[str, str] = {}
        with os.scandir(path) as entries:
            for entry in entries:
                if entry.is_symlink() or len(found) >= _MAX_ENTRIES:
                    continue
                found["/" + "/".join([*parts, entry.name])] = _LISTING if entry.is_dir() else _FILE
        data, index = json.dumps(found).encode(), self._number()
        pieces = (_blob(index, data[n : n + _CHUNK]) for n in range(0, len(data), _CHUNK))
        return (
            encode("body", _OBJECT, index, _LISTING, name) + "".join(pieces) + encode("end", index)
        )

    def _confirmed(self, args: tuple[str, ...]) -> str:
        """The browser is ready, or has a piece: more of the file, then its end."""
        index = args[0]
        file = self._out.get(index)
        if file is None:
            return ""
        if failed(args):
            self._finish(self._out, index, completed=False)
            return ""
        file.in_flight = max(0, file.in_flight - 1)
        answer = []
        while not file.ended and file.in_flight < _IN_FLIGHT:
            data = file.stream.read(_CHUNK)
            if data:
                file.passed(data)
                file.in_flight += 1
                answer.append(_blob(index, data))
            else:
                file.ended = True
                answer.append(encode("end", index))
        if file.ended and not file.in_flight:
            self._finish(self._out, index, completed=True)
        return "".join(answer)
