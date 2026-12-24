"""Keys and mouse of an RDP client, as guacd is told about them.

An RDP client reports the key that was pressed, guacd wants the character. Both ends are
taken as a US keyboard, so the target receives the same physical key and its own keyboard
layout decides what it means, as with a direct connection.
"""

from __future__ import annotations

from src.gateway.guac import encode

_ROWS = {0x02: "1234567890-=", 0x10: "qwertyuiop[]", 0x1E: "asdfghjkl;'`", 0x2B: "\\zxcvbnm,./"}
_SHIFTED = dict(zip("1234567890-=[];'`\\,./", '!@#$%^&*()_+{}:"~|<>?', strict=True))
_PLAIN = {code + n: c for code, row in _ROWS.items() for n, c in enumerate(row)} | {0x39: " "}
SHIFT, CONTROL = (0xFFE1, 0xFFE2), (0xFFE3, 0xFFE4)
_CAPS, _NUM = 0x3A, 0x45
_NAMED = {
    0x01: 0xFF1B,  # Escape
    0x0E: 0xFF08,  # Backspace
    0x0F: 0xFF09,  # Tab
    0x1C: 0xFF0D,  # Enter
    0x1D: 0xFFE3,  # Control
    0x2A: 0xFFE1,  # Shift
    0x36: 0xFFE2,
    0x37: 0xFFAA,  # keypad *
    0x38: 0xFFE9,  # Alt
    0x46: 0xFF14,  # Scroll Lock
    0x4A: 0xFFAD,  # keypad -
    0x4E: 0xFFAB,  # keypad +
    0x56: 0x3C,  # the key beside a European left Shift
    0x57: 0xFFC8,  # F11
    0x58: 0xFFC9,
    **{0x3B + n: 0xFFBE + n for n in range(10)},  # F1 to F10
}
_MOVES = {
    0x47: 0xFF50,  # Home
    0x48: 0xFF52,  # Up
    0x49: 0xFF55,  # Page Up
    0x4B: 0xFF51,  # Left
    0x4D: 0xFF53,  # Right
    0x4F: 0xFF57,  # End
    0x50: 0xFF54,  # Down
    0x51: 0xFF56,  # Page Down
    0x52: 0xFF63,  # Insert
    0x53: 0xFFFF,  # Delete
}
_EXTENDED = {
    **_MOVES,
    0x1C: 0xFF8D,  # keypad Enter
    0x1D: 0xFFE4,
    0x35: 0xFFAF,  # keypad /
    0x37: 0xFF61,  # Print Screen
    0x38: 0xFFEA,
    0x46: 0xFF13,  # Break
    0x5B: 0xFFEB,  # Windows
    0x5C: 0xFFEC,
    0x5D: 0xFF67,  # Menu
}
_KEYPAD = dict(
    zip((0x52, 0x4F, 0x50, 0x51, 0x4B, 0x4C, 0x4D, 0x47, 0x48, 0x49), range(10), strict=True)
)
_KEYPAD_ZERO, _KEYPAD_POINT = 0xFFB0, 0xFFAE

_V, _INSERT = 0x2F, 0x52


class Keyboard:
    def __init__(self) -> None:
        self._down: dict[tuple[int, bool], int] = {}
        self._caps = False
        self._num = True

    def locks(self, *, num: bool, caps: bool) -> str:
        """The client's lock keys, told when its window gets the keyboard. Keys released
        elsewhere are not reported, so all are taken as released."""
        self._num, self._caps = num, caps
        released = "".join(encode("key", keysym, 0) for keysym in self._down.values())
        self._down.clear()
        return released

    def _held(self, keys: tuple[int, int]) -> bool:
        return any(k in keys for k in self._down.values())

    def pastes(self, code: int, *, extended: bool) -> bool:
        """Whether this key, pressed now, asks the target to paste."""
        if code == _V and not extended:
            return self._held(CONTROL)
        return code == _INSERT and self._held(SHIFT) and (extended or not self._num)

    def key(self, code: int, *, extended: bool, pressed: bool) -> str:
        place = (code, extended)
        if not pressed:
            keysym = self._down.pop(place, None)
            return encode("key", keysym, 0) if keysym else ""
        if not extended and code == _CAPS:
            self._caps = not self._caps
            return ""
        if not extended and code == _NUM:
            self._num = not self._num
            return ""
        # A held key repeats as the character it was pressed as.
        keysym = self._down.get(place) or self._keysym(code, extended=extended)
        if keysym is None:
            return ""
        self._down[place] = keysym
        return encode("key", keysym, 1)

    def _keysym(self, code: int, *, extended: bool) -> int | None:
        if extended:
            return _EXTENDED.get(code)
        shift = self._held(SHIFT)
        if (plain := _PLAIN.get(code)) is not None:
            if plain.isalpha():
                return ord(plain.upper() if shift != self._caps else plain)
            return ord(_SHIFTED.get(plain, plain) if shift else plain)
        if self._num and code in _KEYPAD:
            return _KEYPAD_ZERO + _KEYPAD[code]
        if self._num and code == 0x53:
            return _KEYPAD_POINT
        return _NAMED.get(code) or _MOVES.get(code)


def character(code: int, *, pressed: bool) -> str:
    """A character a client sends as such, for example from an on-screen keyboard."""
    if code < 0x20 or 0x7F <= code < 0xA0:
        return ""
    return encode("key", code if code < 0x100 else 0x01000000 | code, int(pressed))


_MOVE, _DOWN = 0x0800, 0x8000
_WHEEL, _WHEEL_DOWN = 0x0200, 0x0100
_BUTTONS = {0x1000: 1, 0x2000: 4, 0x4000: 2}  # left, right, middle
_SCROLL_UP, _SCROLL_DOWN = 8, 16


class Mouse:
    def __init__(self) -> None:
        self._mask = 0

    def event(self, flags: int, x: int, y: int) -> str:
        if flags & _WHEEL:
            turn = _SCROLL_DOWN if flags & _WHEEL_DOWN else _SCROLL_UP
            return encode("mouse", x, y, self._mask | turn) + encode("mouse", x, y, self._mask)
        for flag, bit in _BUTTONS.items():
            if flags & flag:
                self._mask = self._mask | bit if flags & _DOWN else self._mask & ~bit
        return encode("mouse", x, y, self._mask)
