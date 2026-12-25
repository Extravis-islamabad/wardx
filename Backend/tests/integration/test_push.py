"""Notifications on people's own devices, through a made-up push service that opens them."""

from __future__ import annotations

import asyncio
import json
import os
import ssl

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from src.dependencies.push import send_pushes
from src.transport import push, webhook
from tests.integration.approvals_support import run_sql
from tests.integration.safes_support import me, tag
from tests.integration.test_mail import tell
from tests.tls_support import make_cert, server_context

pytestmark = pytest.mark.asyncio(loop_scope="session")


def test_the_example_of_the_standard():
    """RFC 8291, section 5."""
    private = push.unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw")  # gitleaks:allow
    sealed = push.encrypt(
        b"When I grow up, I want to be a watermelon",
        "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
        "BTBZMqHH6r4Tts7J_aSIgg",
        ec.derive_private_key(int.from_bytes(private, "big"), ec.SECP256R1()),
        push.unb64("DGv6ra1nlYgDCS1FRnbzlw"),
    )
    assert push.b64(sealed) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWA"
        "mS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxs"
        "j_Qulcy4a-fN"
    )


class Phone:
    def __init__(self) -> None:
        self.key, self.auth = ec.generate_private_key(ec.SECP256R1()), os.urandom(16)
        self.path = f"/device/{tag()}"
        self.shown: list[dict] = []
        self.answers = 201

    @property
    def point(self) -> bytes:
        return self.key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )

    def open(self, body: bytes) -> dict:
        salt, theirs, sealed = body[:16], body[21:86], body[86:]
        shared = self.key.exchange(
            ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs)
        )
        info = b"WebPush: info\0" + self.point + theirs
        secret = push._derive(shared, self.auth, info, 32)
        key = push._derive(secret, salt, b"Content-Encoding: aes128gcm\0", 16)
        nonce = push._derive(secret, salt, b"Content-Encoding: nonce\0", 12)
        text = AESGCM(key).decrypt(nonce, sealed, None)
        assert text.endswith(b"\x02")
        return json.loads(text[:-1])


class PushCenter:
    def __init__(self) -> None:
        self.cert = make_cert("127.0.0.1")
        self.phones: dict[str, Phone] = {}
        self.headers: dict[str, str] = {}

    async def __aenter__(self) -> PushCenter:
        self._server = await asyncio.start_server(
            self._serve, "127.0.0.1", 0, ssl=server_context(self.cert)
        )
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_) -> None:
        self._server.close()

    async def _serve(self, reader, writer) -> None:
        lines = (await reader.readuntil(b"\r\n\r\n")).decode().split("\r\n")
        self.headers = dict(line.split(": ", 1) for line in lines[1:] if line)
        body = await reader.readexactly(int(self.headers["Content-Length"]))
        phone = self.phones[lines[0].split()[1]]
        if phone.answers == 201:
            phone.shown.append(phone.open(body))
        writer.write(f"HTTP/1.1 {phone.answers} x\r\nContent-Length: 0\r\n\r\n".encode())
        await writer.drain()
        writer.close()

    async def turn_on(self, client, headers, phone=None, expect=201, **body) -> tuple[Phone, dict]:
        phone = phone or Phone()
        self.phones[phone.path] = phone
        shape = {
            "name": "Chrome on Android",
            "endpoint": f"https://127.0.0.1:{self.port}{phone.path}",
            "p256dh": push.b64(phone.point),
            "auth": push.b64(phone.auth),
            "console_url": "https://pamx.example/security",
        }
        resp = await client.post("/push/devices", headers=headers, json={**shape, **body})
        assert resp.status_code == expect, resp.text
        return phone, resp.json().get("data") or resp.json()["error"]


@pytest.fixture
async def center(app, monkeypatch):
    async with PushCenter() as center:
        monkeypatch.setattr(webhook, "refused", lambda _: False)
        monkeypatch.setattr(
            webhook, "_context", lambda: ssl.create_default_context(cadata=center.cert.cert_pem)
        )
        monkeypatch.setattr(push, "known_service", lambda _: True)
        yield center
    await run_sql("DELETE FROM notify.push_devices")
    await run_sql("UPDATE notify.notifications SET push_next_at = NULL")


async def test_a_notification_appears_on_every_device_once(app, client, make_user, center):
    headers = await make_user(f"push-{tag()}")
    who = (await me(client, headers))["id"]
    await tell(app, who, "Before there was a device")
    key = (await client.get("/push/key", headers=headers)).json()["data"]["public_key"]
    phone, saved = await center.turn_on(client, headers)
    laptop, _ = await center.turn_on(client, headers)
    assert "endpoint" not in saved and saved["last_sent_at"] is None

    await tell(app, who, "Ali asks for access", "root on web-01", kind="request.pending")
    assert await send_pushes() == 1 and await send_pushes() == 0
    for device in (phone, laptop):
        [shown] = device.shown
        assert (shown["title"], shown["body"]) == ("Ali asks for access", "root on web-01")
    # Signed with the key the browser was given, for this service only.
    assert center.headers["Urgency"] == "high" and center.headers["TTL"] == "86400"
    signed, public = center.headers["Authorization"].removeprefix("vapid t=").split(", k=")
    assert (
        public
        == key
        == (await client.get("/push/key", headers=headers)).json()["data"]["public_key"]
    )
    verify = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), push.unb64(key))
    claims = jwt.decode(
        signed, verify, algorithms=["ES256"], audience=f"https://127.0.0.1:{center.port}"
    )
    assert claims["sub"] == "https://pamx.example"

    listed = (await client.get("/push/devices", headers=headers)).json()["data"]
    assert len(listed) == 2 and all(d["last_sent_at"] for d in listed)


async def test_what_was_read_in_pamx_is_not_sent(app, client, make_user, center):
    headers = await make_user(f"push-{tag()}")
    phone, _ = await center.turn_on(client, headers)
    await tell(app, (await me(client, headers))["id"], "Read at once")
    await client.post("/notifications/read-all", headers=headers)
    await send_pushes()
    assert not phone.shown


async def test_a_service_that_is_away_is_tried_again_and_a_lost_device_forgotten(
    app, client, make_user, center
):
    headers = await make_user(f"push-{tag()}")
    who = (await me(client, headers))["id"]
    phone, _ = await center.turn_on(client, headers)
    phone.answers = 503
    await tell(app, who, "Hello")
    assert await send_pushes() == 1 and await send_pushes() == 0
    [listed] = (await client.get("/push/devices", headers=headers)).json()["data"]
    assert listed["last_problem"].endswith("answered 503")
    phone.answers = 201
    await run_sql("UPDATE notify.notifications SET push_next_at = now() WHERE push_next_at > now()")
    assert await send_pushes() == 1 and len(phone.shown) == 1

    phone.answers = 410
    await tell(app, who, "Gone")
    await send_pushes()
    assert (await client.get("/push/devices", headers=headers)).json()["data"] == []


async def test_only_own_devices_and_a_browser_belongs_to_who_is_signed_in(
    app, client, make_user, center
):
    first, second = await make_user(f"push-{tag()}"), await make_user(f"push-{tag()}")
    phone, saved = await center.turn_on(client, first)
    path = f"/push/devices/{saved['id']}"
    assert (await client.delete(path, headers=second)).status_code == 404
    assert (await client.post(f"{path}/test", headers=second)).status_code == 404
    assert (await client.post(f"{path}/test", headers=first)).status_code == 200
    assert phone.shown[0]["title"] == "This is a test"
    phone.answers = 403
    assert (await client.post(f"{path}/test", headers=first)).status_code == 502

    await center.turn_on(client, second, phone)
    assert (await client.get("/push/devices", headers=first)).json()["data"] == []
    [theirs] = (await client.get("/push/devices", headers=second)).json()["data"]
    assert (await client.delete(f"/push/devices/{theirs['id']}", headers=second)).status_code == 200


async def test_what_is_refused(client, make_user, center, monkeypatch):
    headers = await make_user(f"push-{tag()}")
    refused = {"expect": 422}
    await center.turn_on(client, headers, console_url="http://10.0.0.5:3741", **refused)
    await center.turn_on(client, headers, p256dh=push.b64(b"\x04" + bytes(64)), **refused)
    await center.turn_on(client, headers, auth="c2hvcnQ", **refused)
    monkeypatch.undo()
    for address in (
        "https://127.0.0.1/x",
        "http://fcm.googleapis.com/x",
        "https://fcm.googleapis.com.evil.example/x",
        "https://evilpush.apple.com/x",
        "https://fcm.googleapis.com:8443/x",
        "https://web.push.apple.com@evil.example/x",
    ):
        await center.turn_on(client, headers, endpoint=address, **refused)
    assert push.known_service("https://web.push.apple.com/Qabc")
    assert push.known_service("https://fcm.googleapis.com/fcm/send/abc")
    assert push.known_service("https://updates.push.services.mozilla.com/wpush/v2/abc")
