"""Changed parts of the screen, packed the way RDP clients unpack them (MS-RDPEGDI planar)."""

from __future__ import annotations

from functools import lru_cache

import numpy as np
from PIL import Image

from src.gateway.rdp.share import Tile

_WIDTH, _HEIGHT = 64, 32
_RLE, _PLAIN = b"\x30", b"\x20"
# Rows as busy as this do not get smaller, and packing them would only cost time.
_BUSY = 0.5
_RUN = 47


@lru_cache(maxsize=20_000)
def pack_row(row: bytes) -> bytes:
    """Run-length coded: control bytes, each with up to 15 plain values and a run of the last."""
    out, at, end = bytearray(), 0, len(row)
    last = 0
    while at < end:
        start = at
        run = 0
        while at < end:
            run = 0
            before = row[at - 1] if at > start else last
            while at + run < end and row[at + run] == before:
                run += 1
            if run >= 3 or at - start == 15:
                break
            at += max(run, 1)
            if at - start > 15:
                at = start + 15
            run = 0
        plain = row[start:at]
        if run < 3:
            run = 0
        if plain:
            last = plain[-1]
        at += run
        first = min(run, 15)
        if 0 < run - first < 3:
            first = run - 3 if run >= 6 else run
        out.append(len(plain) << 4 | first)
        out += plain
        run -= first
        while run:
            part = min(run, _RUN)
            if 0 < run - part < 3:
                part -= 3
            if part >= 32:
                out.append((part - 32) << 4 | 2)
            elif part >= 16:
                out.append((part - 16) << 4 | 1)
            else:
                out.append(part)
            run -= part
    return bytes(out)


def pack(block: np.ndarray) -> bytes:
    """A block of (height, width, RGB), its bottom row first."""
    planes = block.transpose(2, 0, 1)
    delta = np.diff(planes.astype(np.int16), axis=1).astype(np.int8).astype(np.int16)
    coded = np.where(delta < 0, -delta * 2 - 1, delta * 2).astype(np.uint8)
    if np.count_nonzero(coded) > _BUSY * coded.size:
        return _PLAIN + planes.tobytes() + b"\0"
    out = [_RLE]
    for plane, rows in zip(planes, coded, strict=True):
        out.append(pack_row(plane[0].tobytes()))
        out += [pack_row(row.tobytes()) for row in rows]
    packed = b"".join(out)
    plain_size = block.size + 2
    return packed if len(packed) < plain_size else _PLAIN + planes.tobytes() + b"\0"


class Painter:
    """Remembers what the client shows, to send only what differs."""

    def __init__(self) -> None:
        self._shown: np.ndarray | None = None

    def forget(self) -> None:
        self._shown = None

    def changes(self, screen: Image.Image) -> list[Tile]:
        now = np.asarray(screen)
        before, self._shown = self._shown, now.copy()
        if before is None:
            differs = None
        else:
            differs = (now != before).any(axis=2)
            if not differs.any():
                return []
        tiles = []
        height, width = now.shape[:2]
        for top in range(0, height, _HEIGHT):
            if differs is not None and not differs[top : top + _HEIGHT].any():
                continue
            for left in range(0, width, _WIDTH):
                here = np.s_[top : top + _HEIGHT, left : left + _WIDTH]
                if differs is not None and not differs[here].any():
                    continue
                block = now[here][::-1]
                size = block.shape
                tiles.append(Tile(left, top, size[1], size[0], pack(block), packed=True))
        return tiles
