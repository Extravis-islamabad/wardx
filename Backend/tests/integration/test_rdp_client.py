"""Remote desktops in people's own RDP client: client -> gateway -> (fake) guacd."""

from __future__ import annotations

import asyncio
import base64
import io
import os
import shutil
import subprocess

import pytest
from PIL import Image
from sqlalchemy import text

from src.core.config import Settings, get_settings
from src.core.db import session_factory
from src.gateway.guac import InstructionParser, encode
from src.gateway.rdp.listener import RdpListener
from tests.integration.safes_support import new_account
from tests.integration.test_desktop import (  # noqa: F401 — fixtures
    PASSWORD,
    RDP_DOOR,
    _reset,
    desk,
    guacd,
    make_desk,
)
from tests.rdp_client import RdpClient, connect_request

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _picture(colour: str, size: tuple[int, int] = (1024, 768)) -> str:
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "PNG")
    data = base64.b64encode(out.getvalue()).decode()
    return (
        encode("size", 0, *size)
        + encode("img", 1, 14, 0, "image/png", 0, 0)
        + "".join(encode("blob", 1, data[i : i + 6000]) for i in range(0, len(data), 6000))
        + encode("end", 1)
    )


async def _user_name(d, headers=None) -> str:
    resp = await d.client.post(
        f"/accounts/{d.account['id']}/desktop/client", headers=headers or d.user
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert (data["host"], data["port"]) == (get_settings().gateway_public_host, RDP_DOOR)
    return data["username"]


async def _received(fake, opcode: str) -> tuple[str, ...]:
    async with asyncio.timeout(10):
        while not (found := [i for i in fake.received if i[0] == opcode]):  # noqa: ASYNC110
            await asyncio.sleep(0.05)
    return found[0]


async def test_a_desktop_opens_in_an_rdp_client_and_is_recorded(make_desk, guacd):  # noqa: F811
    d = await make_desk()
    guacd.after_ready = _picture("navy") + encode("sync", 1000)
    client = await RdpClient().open(d.node.rdp.port, await _user_name(d), width=1026)
    assert client.size == (1024, 768)
    assert (await client.picture())[0] == (0, 0, 64, 32)
    [asked] = guacd.connects
    assert asked["password"] == PASSWORD and asked["ignore-cert"] == "false"
    assert (await _received(guacd, "sync"))[1] == "1000"
    await client.key(0x1E)
    assert (await _received(guacd, "key"))[1:] == ("97", "1")
    client.close()

    row = await d.session()
    assert (row["status"], row["mode"], row["client_ip"]) == ("closed", "desktop", "127.0.0.1")
    rec = await d.client.get(f"/sessions/{row['id']}/recording", headers=d.admin)
    assert rec.headers["x-wardx-recording-verified"] == "true"
    assert encode("size", 0, 1024, 768) in rec.text and "3.key" not in rec.text


async def test_a_ticket_opens_one_desktop_and_nothing_else_does(make_desk, guacd):  # noqa: F811
    d = await make_desk()
    guacd.after_ready = _picture("green") + encode("sync", 1000)
    name = await _user_name(d)
    first = await RdpClient().open(d.node.rdp.port, name)
    await first.picture()
    for bad in (name, "admin", ""):
        client = await RdpClient().open(d.node.rdp.port, bad)
        assert await client.picture()  # the reason, on the screen
        client.close()
    first.close()
    assert len(guacd.connects) == 1


async def test_ending_a_session_shows_why_and_disconnects(make_desk, guacd):  # noqa: F811
    d = await make_desk()
    guacd.after_ready = _picture("green") + encode("sync", 1000)
    client = await RdpClient().open(d.node.rdp.port, await _user_name(d))
    await client.picture()
    async with session_factory()() as s:
        found = await s.execute(
            text("SELECT id FROM access.sessions WHERE account_id = :a AND status = 'active'"),
            {"a": d.account["id"]},
        )
    ended = await d.client.post(f"/sessions/{found.scalar_one()}/terminate", headers=d.admin)
    assert ended.status_code in (200, 202), ended.text
    assert await client.picture()
    assert await client.ended()
    assert (await d.session())["status"] == "terminated"


async def test_a_client_without_tls_and_noise_are_turned_away(make_desk, guacd):  # noqa: F811
    d = await make_desk()
    for hello in (connect_request(0), b"GET / HTTP/1.1\r\n\r\n", b"\x03\x00\xff\xff" + b"x" * 9):
        reader, writer = await asyncio.open_connection("127.0.0.1", d.node.rdp.port)
        writer.write(hello)
        writer.write_eof()
        async with asyncio.timeout(5):
            answer = await reader.read(100)
        assert answer == b"" or answer[11] == 3
        writer.close()
    assert guacd.connects == []


async def test_who_may_ask_and_only_for_remote_desktops(make_desk, client, make_user):  # noqa: F811
    d = await make_desk()
    url = f"/accounts/{d.account['id']}/desktop/client"
    assert (await client.post(url)).status_code == 401
    assert (await client.post(url, headers=await make_user("rdp-stranger"))).status_code == 404
    ssh = await new_account(client, d.admin, d.account["safe"]["id"])
    refused = await client.post(f"/accounts/{ssh['id']}/desktop/client", headers=d.user)
    assert refused.status_code == 409
    info = (await client.get("/gateway/info", headers=d.user)).json()["data"]
    assert info["rdp_client"] is True
    get_settings().rdp_public_port = 0
    try:
        assert (await client.post(url, headers=d.user)).status_code == 409
    finally:
        get_settings().rdp_public_port = RDP_DOOR


# ── A real client ──


class _Desk:
    """In the place of the gateway's sessions: draws, and keeps what the client sends."""

    def __init__(self, key_file: str) -> None:
        self.settings = Settings(
            gateway_host_key_file=key_file, gateway_listen_host="127.0.0.1", guacd_host="x"
        )
        self.received = ""
        self.user = ""

    async def serve(self, screen, ticket, address, size) -> None:
        self.user = ticket
        screen.transfers = frozenset({"paste", "copy"})
        copied = base64.b64encode("from the désk".encode()).decode()
        await screen.send_text(_picture("red", size[:2]) + encode("sync", 1))
        await screen.send_text(
            encode("clipboard", 3, "text/plain") + encode("blob", 3, copied) + encode("end", 3)
        )
        while True:
            self.received += await screen.receive_text()


async def _run(command: str, **kwargs) -> bytes:
    done = await asyncio.to_thread(
        subprocess.run, ["sh", "-c", command], capture_output=True, timeout=20, **kwargs
    )
    return done.stdout


@pytest.mark.skipif(
    not (os.environ.get("DISPLAY") and shutil.which("xfreerdp3") and shutil.which("xdotool")),
    reason="needs FreeRDP's client, xdotool, xclip, ImageMagick and a display",
)
async def test_freerdp_shows_it_types_and_pastes(tmp_path):
    seen = _Desk(str(tmp_path / "host_key"))
    door = RdpListener(seen)
    await door.start()
    client = subprocess.Popen(  # noqa: ASYNC220, S603
        ["xfreerdp3", f"/v:127.0.0.1:{door.port}", "/u:a.ticket", "/p:", "/cert:ignore",  # noqa: S607
         "/sec:tls", "/bpp:32", "/size:800x600", "+clipboard"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )  # fmt: skip
    try:
        colour = b""
        async with asyncio.timeout(20):
            while b"red" not in colour and b"#FF0000" not in colour:
                await asyncio.sleep(0.5)
                colour = await _run(
                    "w=$(xdotool search --name FreeRDP | tail -1); "
                    "import -window $w -crop 1x1+400+300 -depth 8 txt:-"
                )
        assert seen.user == "a.ticket"
        copied = await _run("timeout 3 xclip -o -selection clipboard")
        assert copied.decode() == "from the désk"
        await _run(
            "w=$(xdotool search --name FreeRDP | tail -1); xdotool windowfocus $w; sleep 0.5; "
            "xdotool mousemove --window $w 100 90 click 1; xdotool type 'aB3?'"
        )
        await _run("xclip -i -selection clipboard >/dev/null 2>&1", input="mera €".encode())
        await asyncio.sleep(1)
        await _run("xdotool key ctrl+v")
        await asyncio.sleep(2)
    finally:
        client.terminate()
        client.wait()
        await door.stop()
    got = [(i.opcode, *i.args) for i in InstructionParser().feed(seen.received)]
    assert ("mouse", "100", "90", "1") in got and ("sync", "1") in got
    typed = [chr(int(i[1])) for i in got if i[0] == "key" and i[2] == "1" and int(i[1]) < 128]
    assert "".join(typed) == "aB3?v"
    pasted = next(n for n, i in enumerate(got) if i[0] == "blob")
    assert base64.b64decode(got[pasted][2]).decode() == "mera €"
    assert pasted < got.index(("key", str(ord("v")), "1"))
