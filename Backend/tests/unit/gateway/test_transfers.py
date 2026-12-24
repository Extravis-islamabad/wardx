"""What crosses a remote desktop: let through, measured, and never recorded."""

from __future__ import annotations

import base64
import hashlib
import json

import pytest

from src.gateway.file_transfers import FileTransfers
from src.gateway.guac import Instruction, InstructionParser, encode
from src.gateway.shared_folder import FolderFull, SharedFolder, clear_leftovers
from src.gateway.transfers import ClipboardTransfers

ALL = frozenset({"paste", "copy", "upload", "download"})


def _parse(raw: str) -> list[Instruction]:
    return InstructionParser().feed(raw)


def _i(*elements) -> Instruction:
    return _parse(encode(*elements))[0]


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def _send(t: ClipboardTransfers, *instructions) -> list[tuple[str, str]]:
    return [t.from_user(_i(*i)) for i in instructions]


# ── Texts ──


def test_no_text_passes_a_folder_that_allows_none():
    t = ClipboardTransfers(frozenset({"upload", "download"}))
    text = (("clipboard", 0, "text/plain"), ("blob", 0, _b64(b"x")), ("end", 0))
    assert set(_send(t, *text, ("blob", 9, _b64(b"x")), ("blob",))) == {("", "")}
    assert {t.from_target(_i(*i)) for i in text} == {(False, False)}
    t.close()
    assert t.crossed() == []


def test_each_direction_is_its_own_right():
    t = ClipboardTransfers(frozenset({"copy"}))
    assert _send(t, ("clipboard", 0, "text/plain")) == [("", "")]
    assert t.from_target(_i("clipboard", 0, "text/plain")) == (True, False)


def test_texts_are_measured_but_leave_no_hash():
    t = ClipboardTransfers(ALL)
    _send(t, ("clipboard", 0, "text/plain"), ("blob", 0, _b64(b"hallo")), ("end", 0))
    for i in (("clipboard", 0, "text/plain"), ("blob", 0, _b64(b"hi")), ("end", 0)):
        assert t.from_target(_i(*i)) == (True, False)
    assert [(c.action, c.size, c.sha256, c.completed) for c in t.crossed()] == [
        ("paste", 5, None, True),
        ("copy", 2, None, True),
    ]
    assert t.crossed() == []


def test_a_text_beyond_the_limit_is_cut_off_on_both_sides(monkeypatch):
    monkeypatch.setattr("src.gateway.transfers._MAX_BYTES", 5)
    t = ClipboardTransfers(ALL)
    _send(t, ("clipboard", 1, "text/plain"))
    assert t.from_user(_i("blob", 1, _b64(b"123456"))) == (
        encode("end", 1),
        encode("ack", 1, "Too large", 0x030D),
    )
    assert _send(t, ("blob", 1, _b64(b"7")), ("end", 1)) == [("", "")] * 2
    assert [c.completed for c in t.crossed()] == [False]


def test_the_picture_is_recorded_even_on_a_reused_stream():
    t = ClipboardTransfers(ALL)
    t.from_target(_i("clipboard", 1, "text/plain"))
    assert t.from_target(_i("img", 1, 14, 0, "image/png", 0, 0)) == (True, True)
    assert t.from_target(_i("blob", 1, _b64(b"png"))) == (True, True)


def test_files_from_guacd_are_not_passed_on():
    t = ClipboardTransfers(ALL)
    for i in (("file", 1, "a/b", "x"), ("body", 0, 1, "a/b", "/x"), ("filesystem", 0, "x")):
        assert t.from_target(_i(*i)) == (False, False)


# ── Files ──


@pytest.fixture
def drive(tmp_path):
    root = tmp_path / "drive"
    root.mkdir()
    return root


def _files(drive, allowed=ALL, limit=100_000) -> FileTransfers:
    return FileTransfers(drive, frozenset(allowed), limit, "PAMX")


def _ask(t: FileTransfers, *elements) -> list[Instruction]:
    return _parse(t.handle(_i(*elements)))


def test_an_upload_lands_on_the_drive(drive):
    t = _files(drive)
    assert _ask(t, "file", 3, "a/b", "..\\..\\bad\nname:.txt")[0].args == ("3", "Ready", "0")
    for part in (b"one", b"two"):
        assert _ask(t, "blob", 3, _b64(part))[0].args[2] == "0"
    assert _ask(t, "end", 3) == []
    [stored] = drive.iterdir()
    assert stored.read_bytes() == b"onetwo" and not set(stored.name) & set("\\/:\n")
    [done] = t.crossed()
    assert (done.action, done.name, done.size, done.completed) == ("upload", stored.name, 6, True)
    assert done.sha256 == hashlib.sha256(b"onetwo").hexdigest()


def test_an_upload_too_large_or_cut_off_leaves_nothing(drive):
    t = _files(drive, limit=5)
    _ask(t, "file", 1, "a/b", "big")
    assert _ask(t, "blob", 1, _b64(b"123456"))[0].args[2] == str(0x030D)
    assert t.handle(_i("blob", 1, _b64(b"7"))) is None  # and nobody else wants it
    _ask(t, "file", 2, "a/b", "half")
    _ask(t, "blob", 2, _b64(b"123"))
    t.close()
    assert [(c.name, c.completed) for c in t.crossed()] == [("big", False), ("half", False)]
    assert list(drive.iterdir()) == []


def test_a_large_file_comes_piece_by_piece(drive):
    data = bytes(range(256)) * 1000
    (drive / "deep").mkdir()
    (drive / "deep" / "big.bin").write_bytes(data)
    t = _files(drive)
    [body] = _ask(t, "get", 0, "/deep/big.bin")
    index, name = body.args[1], body.args[3]
    assert name == "/deep/big.bin" and int(index) > 64
    waiting, got = _ask(t, "ack", index, "Ready", 0), b""
    assert len(waiting) == 16
    while waiting:
        piece = waiting.pop(0)
        if piece.opcode == "end":
            assert not waiting
            break
        got += base64.b64decode(piece.args[1])
        waiting += _ask(t, "ack", index, "OK", 0)
        waiting.sort(key=lambda i: i.opcode == "end")
    assert got == data
    [done] = t.crossed()
    assert (done.name, done.size, done.completed) == ("deep/big.bin", len(data), True)
    assert done.sha256 == hashlib.sha256(data).hexdigest()


def test_a_download_given_up_is_reported_so(drive):
    (drive / "a").write_bytes(b"x")
    t = _files(drive)
    index = _ask(t, "get", 0, "/a")[0].args[1]
    assert t.handle(_i("ack", index, "Cancelled", 0x0100)) == ""
    assert [c.completed for c in t.crossed()] == [False]


def test_the_drive_is_listed_and_nothing_outside_it(drive, tmp_path):
    (tmp_path / "secret").write_bytes(b"no")
    (drive / "sub").mkdir()
    (drive / "a.txt").write_bytes(b"x")
    t = _files(drive)
    body, *pieces, end = _ask(t, "get", 0, "/")
    listed = json.loads(b"".join(base64.b64decode(p.args[1]) for p in pieces))
    assert set(listed) == {"/a.txt", "/sub"} and listed["/sub"] == body.args[2]
    assert end.opcode == "end" and t.crossed() == []
    for outside in (
        "/../secret",
        "../secret",
        "/sub/../../secret",
        str(tmp_path / "secret"),
        "/no",
    ):
        assert _ask(t, "get", 0, outside) == []


def test_files_need_their_right(drive):
    (drive / "a.txt").write_bytes(b"x")
    assert _ask(_files(drive, {"upload"}), "get", 0, "/a.txt") == []
    assert _ask(_files(drive, {"download"}), "file", 1, "a/b", "b")[0].args[2] == str(0x0303)
    assert [f.name for f in drive.iterdir()] == ["a.txt"]


def test_other_instructions_are_not_its_business(drive):
    t = _files(drive)
    for i in (("key", 1, 1), ("ack", 5, "OK", 0), ("clipboard", 0, "text/plain"), ("end", 0)):
        assert t.handle(_i(*i)) is None


async def test_the_shared_folder_is_limited_and_goes_away(tmp_path, monkeypatch):
    monkeypatch.setattr("src.gateway.shared_folder._CHECK_SECONDS", 0.01)
    root = tmp_path / "files"
    clear_leftovers(str(root))
    folder = SharedFolder(str(root), "one")
    await folder.create()
    (folder.path / "deep").mkdir()
    (folder.path / "deep" / "big").write_bytes(b"x" * 100)
    with pytest.raises(FolderFull):
        await folder.watch(99)
    await folder.remove()
    assert list(root.iterdir()) == []
    (root / "old").mkdir()
    clear_leftovers(str(root))
    assert list(root.iterdir()) == []
