"""guacd's drawing instructions turned back into a picture, for clients that are not a browser.

guacd draws on numbered layers: 0 is the screen, positive numbers lie on top of it, negative
ones are out of sight and only copied from.
"""

from __future__ import annotations

import io
import warnings
from dataclasses import dataclass

from PIL import Image

from src.gateway.guac import GuacError, Instruction
from src.gateway.transfers import decode

_MAX_SIDE = 8192
_MAX_LAYERS = 512
_MAX_IMAGE = 32_000_000
_SOURCE = 12  # the channel masks guacd uses: replace, or (anything else) lay over
_CLEAR = (0, 0, 0, 0)

Box = tuple[int, int, int, int]


@dataclass
class _Upload:
    mask: int
    layer: int
    x: int
    y: int
    data: bytearray


@dataclass(frozen=True)
class PointerImage:
    hot_x: int
    hot_y: int
    image: Image.Image


def _numbers(values: tuple[str, ...], count: int) -> list[int]:
    try:
        return [int(v) for v in values[:count]]
    except ValueError as exc:
        raise GuacError("malformed drawing") from exc


class Canvas:
    def __init__(self, width: int, height: int) -> None:
        self.screen = Image.new("RGB", (width, height))
        self.pointer: PointerImage | None = None  # a new one since it was last taken
        self._layers: dict[int, Image.Image] = {}
        self._places: dict[int, tuple[int, int, int]] = {}  # x, y, z of visible layers
        self._uploads: dict[str, _Upload] = {}
        self._paths: dict[int, Box] = {}
        self.changed = True

    def draw(self, instruction: Instruction) -> None:
        handler = getattr(self, f"_do_{instruction.opcode}", None)
        if handler is not None:
            try:
                handler(instruction.args)
            except (IndexError, TypeError) as exc:
                raise GuacError("malformed drawing") from exc

    # ── Layers ──

    def _layer(self, index: int) -> Image.Image:
        if index not in self._layers:
            if len(self._layers) >= _MAX_LAYERS:
                raise GuacError("too many layers")
            size = self.screen.size if index == 0 else (1, 1)
            self._layers[index] = Image.new("RGBA", size, _CLEAR)
        return self._layers[index]

    def _room(self, index: int, right: int, bottom: int) -> Image.Image:
        """The layer; one out of sight grows to hold what is drawn on it."""
        layer = self._layer(index)
        if index < 0 and (right > layer.width or bottom > layer.height):
            layer = self._resize(index, max(right, layer.width), max(bottom, layer.height))
        return layer

    def _resize(self, index: int, width: int, height: int) -> Image.Image:
        if not (0 <= width <= _MAX_SIDE and 0 <= height <= _MAX_SIDE):
            raise GuacError("layer too large")
        old = self._layer(index)
        new = Image.new("RGBA", (max(width, 1), max(height, 1)), _CLEAR)
        new.paste(old, (0, 0))
        self._layers[index] = new
        return new

    def _do_size(self, args: tuple[str, ...]) -> None:
        index, width, height = _numbers(args, 3)
        self._resize(index, width, height)
        self.changed |= index >= 0

    def _do_move(self, args: tuple[str, ...]) -> None:
        index, _, x, y, z = _numbers(args, 5)
        self._places[index] = (x, y, z)
        self.changed = True

    def _do_dispose(self, args: tuple[str, ...]) -> None:
        index = _numbers(args, 1)[0]
        for kept in (self._layers, self._places, self._paths):
            kept.pop(index, None)
        self.changed |= index >= 0

    # ── Drawing ──

    def _put(self, mask: int, index: int, x: int, y: int, image: Image.Image) -> None:
        layer = self._room(index, x + image.width, y + image.height)
        if mask == _SOURCE:
            layer.paste(image, (x, y))
        else:
            left, top = max(-x, 0), max(-y, 0)
            if left < image.width and top < image.height and x < layer.width and y < layer.height:
                layer.alpha_composite(image, (max(x, 0), max(y, 0)), (left, top))
        self.changed |= index >= 0

    def _do_img(self, args: tuple[str, ...]) -> None:
        mask, layer = _numbers(args[1:], 2)
        x, y = _numbers(args[4:], 2)
        if len(self._uploads) >= _MAX_LAYERS:
            raise GuacError("too many images")
        self._uploads[args[0]] = _Upload(mask, layer, x, y, bytearray())

    def _do_blob(self, args: tuple[str, ...]) -> None:
        if (upload := self._uploads.get(args[0])) is not None:
            upload.data += decode(args[1])
            if len(upload.data) > _MAX_IMAGE:
                raise GuacError("image too large")

    def _do_end(self, args: tuple[str, ...]) -> None:
        if (upload := self._uploads.pop(args[0], None)) is None:
            return
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                image = Image.open(io.BytesIO(upload.data), formats=("PNG", "JPEG", "WEBP"))
                if max(image.size) > _MAX_SIDE:
                    raise GuacError("image too large")
                image = image.convert("RGBA")
        except (OSError, ValueError, SyntaxError, Warning, Image.DecompressionBombError) as exc:
            raise GuacError("unreadable image") from exc
        self._put(upload.mask, upload.layer, upload.x, upload.y, image)

    def _source(self, args: tuple[str, ...]) -> Image.Image | None:
        index, x, y, width, height = _numbers(args, 5)
        layer = self._layer(index)
        box = (max(x, 0), max(y, 0), min(x + width, layer.width), min(y + height, layer.height))
        return layer.crop(box) if box[0] < box[2] and box[1] < box[3] else None

    def _do_copy(self, args: tuple[str, ...]) -> None:
        mask, index, x, y = _numbers(args[5:], 4)
        if (image := self._source(args)) is not None:
            self._put(mask, index, x, y, image)

    def _do_rect(self, args: tuple[str, ...]) -> None:
        index, x, y, width, height = _numbers(args, 5)
        box = (x, y, x + width, y + height)
        if (old := self._paths.get(index)) is not None:
            box = (*map(min, old[:2], box[:2]), *map(max, old[2:], box[2:]))
        self._paths[index] = box

    def _do_cfill(self, args: tuple[str, ...]) -> None:
        mask, index, *colour = _numbers(args, 6)
        if (box := self._paths.pop(index, None)) is None:
            return
        layer = self._room(index, box[2], box[3])
        left, top = max(box[0], 0), max(box[1], 0)
        right, bottom = min(box[2], layer.width), min(box[3], layer.height)
        if left < right and top < bottom:
            fill = Image.new("RGBA", (right - left, bottom - top), tuple(c & 255 for c in colour))
            self._put(mask, index, left, top, fill)

    def _do_cursor(self, args: tuple[str, ...]) -> None:
        hot_x, hot_y = _numbers(args, 2)
        if (image := self._source(args[2:])) is not None:
            self.pointer = PointerImage(hot_x, hot_y, image)

    # ── The result ──

    def compose(self) -> Image.Image:
        """The screen as it looks now."""
        self.changed = False
        self.screen.paste((0, 0, 0), (0, 0, *self.screen.size))
        visible = sorted(i for i in self._layers if i >= 0)
        for index in sorted(visible, key=lambda i: self._places.get(i, (0, 0, 0))[2] if i else -1):
            x, y, _ = self._places.get(index, (0, 0, 0))
            layer = self._layers[index]
            self.screen.paste(layer, (x, y), layer)
        return self.screen
