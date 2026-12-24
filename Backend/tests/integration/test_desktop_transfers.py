"""Clipboard and files of a remote desktop: the folder decides, and all of it is on record."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from pathlib import Path

import pytest
from sqlalchemy import text

from src.core.config import get_settings
from src.core.db import session_factory
from src.gateway.guac import InstructionParser, encode
from tests.integration.safes_support import tag
from tests.integration.test_desktop import (  # noqa: F401 — fixtures
    _reset,
    _until,
    desk,
    guacd,
    make_desk,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

TEXT = "a-text-that-may-be-a-password"
DATA = b"what the file holds"


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


@pytest.fixture
def files(desk, tmp_path, monkeypatch):  # noqa: F811
    for settings in (desk.settings, get_settings()):
        monkeypatch.setattr(settings, "desktop_files_dir", str(tmp_path))
    return tmp_path


async def _allow(d, *transfers: str) -> None:
    saved = await d.client.put(
        f"/safes/{d.account['safe']['id']}/desktop",
        headers=d.admin,
        json={"desktop_transfers": list(transfers)},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["data"]["desktop_transfers"] == sorted(transfers)


async def _until_ack(ws, index: str, count: int) -> list[tuple[str, ...]]:
    acks: list[tuple[str, ...]] = []
    while len(acks) < count:
        acks += [i for i in await _until(ws, "ack") if i[:2] == ("ack", index)]
    return acks


async def _received(fake, *instruction: str) -> None:
    for _ in range(60):
        if instruction in fake.received:
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"{instruction} not in {fake.received}")


async def test_texts_and_files_cross_and_are_on_record(make_desk, guacd, files):  # noqa: F811
    d = await make_desk()
    await _allow(d, "paste", "copy", "upload", "download")
    opened = await d.client.post(f"/accounts/{d.account['id']}/desktop", headers=d.user)
    given = opened.json()["data"]
    assert given["transfers"] == ["copy", "download", "paste", "upload"]
    async with d.connect(given["ticket"]) as ws:
        await _until(ws, "sync")
        [asked] = guacd.connects
        assert asked["disable-copy"] == asked["disable-paste"] == "false"
        assert asked["enable-drive"] == "true" and asked["disable-upload"] == "true"
        folder = Path(asked["drive-path"])
        assert folder.parent == files and list(files.iterdir()) == [folder]
        (folder / "left.txt").write_bytes(DATA)

        await ws.send(
            encode("clipboard", 0, "text/plain")
            + encode("blob", 0, _b64(TEXT.encode()))
            + encode("end", 0)
            + encode("file", 1, "text/plain", "in.txt")
            + encode("blob", 1, _b64(DATA))
            + encode("end", 1)
        )
        acks = await _until_ack(ws, "1", 2)
        assert all(a[3] == "0" for a in acks)
        assert (folder / "in.txt").read_bytes() == DATA
        await _received(guacd, "end", "0")
        assert ("blob", "0", _b64(TEXT.encode())) in guacd.received

        await ws.send(encode("get", 0, "/"))
        seen = await _until(ws, "end")
        [[_, _, index, _, _]] = [i for i in seen if i[0] == "body"]
        listing = json.loads(base64.b64decode(next(i[2] for i in seen if i[0] == "blob")))
        assert set(listing) == {"/left.txt", "/in.txt"}

        await ws.send(encode("get", 0, "/left.txt"))
        [body] = [i for i in await _until(ws, "body") if i[0] == "body"]
        index = body[2]
        await ws.send(encode("ack", index, "Ready", 0))
        assert ("blob", index, _b64(DATA)) in await _until(ws, "end")
        await ws.send(encode("ack", index, "OK", 0))

        await guacd.send(
            encode("clipboard", 5, "text/plain")
            + encode("blob", 5, _b64(TEXT.encode()))
            + encode("end", 5)
            + encode("sync", 2000)
        )
        assert ("clipboard", "5", "text/plain") in await _until(ws, "sync")
        await ws.send(encode("file", 2, "text/plain", "cut.txt") + encode("blob", 2, _b64(b"abc")))
        await _until_ack(ws, "2", 2)
        # Nothing about files reached guacd.
        assert not {"file", "get", "put"} & {i[0] for i in guacd.received}
        assert not [i for i in guacd.received if i[0] == "ack" and i[1] == index]
    row = await d.session()
    assert list(files.iterdir()) == []

    listed = await d.client.get(f"/sessions/{row['id']}/transfers", headers=d.user)
    digest = hashlib.sha256(DATA).hexdigest()
    assert [
        (t["action"], t["file_name"], t["size_bytes"], t["sha256"], t["completed"])
        for t in listed.json()["data"]
    ] == [
        ("paste", None, len(TEXT), None, True),
        ("upload", "in.txt", len(DATA), digest, True),
        ("download", "left.txt", len(DATA), digest, True),
        ("copy", None, len(TEXT), None, True),
        ("upload", "cut.txt", 3, hashlib.sha256(b"abc").hexdigest(), False),
    ]
    async with session_factory()() as s:
        audited = (
            await s.execute(
                text(
                    "SELECT action, outcome, details::text FROM audit.events "
                    "WHERE object_id = :i AND action IN "
                    "('session.paste', 'session.copy', 'session.upload', 'session.download')"
                ),
                {"i": str(row["id"])},
            )
        ).all()
    assert len(audited) == 5 and [a[1] for a in audited].count("failure") == 1
    assert TEXT not in str(audited)

    # Neither the texts nor the files are in the recording.
    rec = await d.client.get(f"/sessions/{row['id']}/recording", headers=d.admin)
    assert rec.headers["x-wardx-recording-verified"] == "true"
    assert _b64(TEXT.encode()) not in rec.text and _b64(DATA) not in rec.text


async def test_a_folder_allows_nothing_until_told(make_desk, guacd, files):  # noqa: F811
    d = await make_desk()
    opened = await d.client.post(f"/accounts/{d.account['id']}/desktop", headers=d.user)
    assert opened.json()["data"]["transfers"] == []
    async with d.connect(opened.json()["data"]["ticket"]) as ws:
        await _until(ws, "sync")
        assert guacd.connects[0]["disable-copy"] == "true"
        assert guacd.connects[0]["enable-drive"] == ""
        await ws.send(
            encode("clipboard", 0, "text/plain")
            + encode("blob", 0, _b64(b"x"))
            + encode("file", 1, "text/plain", "in.txt")
            + encode("sync", 1000)
        )
        await _received(guacd, "sync", "1000")
        assert guacd.received == [("sync", "1000")]
    row = await d.session()
    listed = await d.client.get(f"/sessions/{row['id']}/transfers", headers=d.user)
    assert listed.json()["data"] == [] and list(files.iterdir()) == []


async def test_without_a_place_for_files_only_texts_cross(make_desk, guacd):  # noqa: F811
    d = await make_desk()
    await _allow(d, "paste", "upload")
    opened = await d.client.post(f"/accounts/{d.account['id']}/desktop", headers=d.user)
    assert opened.json()["data"]["transfers"] == ["paste"]
    async with d.connect(opened.json()["data"]["ticket"]) as ws:
        await _until(ws, "sync")
    assert guacd.connects[0]["enable-drive"] == ""


async def test_a_transfer_that_cannot_be_recorded_ends_the_session(
    make_desk,  # noqa: F811
    guacd,  # noqa: F811
    desk,  # noqa: F811
    monkeypatch,
):
    d = await make_desk()
    await _allow(d, "paste")

    async def broken(*_args, **_kwargs):
        raise RuntimeError("no database")

    monkeypatch.setattr("src.gateway.broker.Broker.record_transfer", broken)
    async with d.connect(await d.ticket()) as ws:
        await _until(ws, "sync")
        await ws.send(encode("clipboard", 0, "text/plain") + encode("end", 0))
        last = (await _until(ws, "error"))[-1]
    assert "could not be recorded" in last[1]
    assert (await d.session())["status"] == "failed"


async def test_who_decides_and_what_follows(make_desk, client, admin, make_user):  # noqa: F811
    d = await make_desk()
    folder = d.account["safe"]["id"]
    url = f"/safes/{folder}/desktop"
    child = await client.post(
        "/safes", headers=admin, json={"name": f"below-{tag()}", "parent_id": folder}
    )
    assert child.status_code == 201, child.text
    below = f"/safes/{child.json()['data']['id']}/desktop"

    body = {"desktop_transfers": ["copy", "copy", "paste"]}
    assert (await client.put(url, headers=d.user, json=body)).status_code == 403
    stranger = await make_user(f"desk-{tag()}")
    assert (await client.get(url, headers=stranger)).status_code == 404
    assert (await client.get(url, headers=d.user)).json()["data"]["desktop_transfers"] == []
    saved = await client.put(url, headers=d.admin, json=body)
    assert saved.json()["data"]["desktop_transfers"] == ["copy", "paste"]
    assert saved.json()["data"]["available"] == ["copy", "paste"]
    # The folder below follows, and cannot decide for itself.
    got = await client.get(below, headers=admin)
    assert got.json()["data"]["desktop_transfers"] == ["copy", "paste"]
    assert (await client.put(below, headers=admin, json=body)).status_code == 409
    wrong = {"desktop_transfers": ["print"]}
    assert (await client.put(url, headers=d.admin, json=wrong)).status_code == 422


async def test_keys_are_kept_only_where_the_folder_says_so(make_desk, guacd):  # noqa: F811
    d = await make_desk()
    url = f"/safes/{d.account['safe']['id']}/desktop"
    saved = await d.client.put(
        url, headers=d.admin, json={"desktop_transfers": [], "desktop_keys": True}
    )
    assert saved.json()["data"]["desktop_keys"] is True
    # Left out, it stays.
    saved = await d.client.put(url, headers=d.admin, json={"desktop_transfers": []})
    assert saved.json()["data"]["desktop_keys"] is True

    async with d.connect(await d.ticket()) as ws:
        # The person is told, and even a key pressed before the first picture is kept.
        await ws.send(encode("key", 104, 1) + encode("key", 104, 0))
        seen = await _until(ws, "msg")
        assert any("recorded" in i[2] for i in seen if i[0] == "msg")
        await ws.send(encode("key", 105, 1) + encode("key", "x", 1))
        await _received(guacd, "key", "105", "1")
        await asyncio.sleep(0.1)
    row = await d.session()
    rec = await d.client.get(f"/sessions/{row['id']}/recording", headers=d.admin)
    assert rec.headers["x-wardx-recording-verified"] == "true"
    kept = [i for i in InstructionParser().feed(rec.text) if i.opcode in ("sync", "key")]
    assert kept[0].opcode == "sync"  # a player fails on a key before it
    assert [i.args[:2] for i in kept if i.opcode == "key"] == [
        ("104", "1"),
        ("104", "0"),
        ("105", "1"),
    ]
    assert all(int(i.args[2]) >= int(kept[0].args[0]) for i in kept if i.opcode == "key")
