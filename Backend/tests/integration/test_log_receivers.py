"""The audit trail at a SIEM: sent once, in order, and caught up after an outage."""

from __future__ import annotations

import asyncio
import json
import re

import pytest

from src.dependencies.log_receivers import send_audit_trail
from src.transport import webhook
from tests.integration.approvals_support import run_sql
from tests.integration.safes_support import tag
from tests.tls_support import make_cert, server_context

pytestmark = pytest.mark.asyncio(loop_scope="session")


class LogServer:
    """Keeps what it is sent; ``rude``: hangs up without reading."""

    def __init__(self, cert=None) -> None:
        self.cert, self.got, self.rude = cert, b"", False

    async def __aenter__(self) -> LogServer:
        tls = server_context(self.cert) if self.cert else None
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", 0, ssl=tls)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_) -> None:
        self._server.close()

    async def _serve(self, reader, writer) -> None:
        if self.rude:
            writer.transport.abort()
            return
        while part := await reader.read(65536):
            self.got += part
        writer.close()

    async def events(self) -> list[dict]:
        await asyncio.sleep(0.1)  # over TLS the sender does not wait for the reader
        return [json.loads(line.split(" - ", 2)[2]) for line in self.got.decode().splitlines()]


@pytest.fixture(autouse=True)
async def clean(app, monkeypatch):
    monkeypatch.setattr(webhook, "refused", lambda _: False)
    yield
    await run_sql("DELETE FROM notify.log_receivers")


async def add(client, admin, port, expect=201, receiver=None, **body) -> dict:
    body = {
        "name": f"siem-{tag()}",
        "host": "127.0.0.1",
        "port": port,
        "transport": "tcp",
        "format": "json",
        **body,
    }
    path = f"/log-receivers/{receiver}" if receiver else "/log-receivers"
    send = client.put if receiver else client.post
    resp = await send(path, headers=admin, json=body)
    assert resp.status_code == expect, resp.text
    return resp.json().get("data") or resp.json()["error"]


async def shown(client, admin, receiver) -> dict:
    data = (await client.get("/log-receivers", headers=admin)).json()["data"]
    return next(r for r in data if r["id"] == receiver["id"])


async def due() -> None:
    await run_sql("UPDATE notify.log_receivers SET next_at = NOW()")


async def test_every_event_once_and_in_order(client, admin, make_user):
    async with LogServer() as there:
        receiver = await add(client, admin, there.port)
        assert await send_audit_trail() == 1
        assert [e["action"] for e in await there.events()] == ["log_receiver.create"]
        # Someone else than the administrator, whose views other tests count.
        someone = await make_user(f"siem-{tag()}")
        assert (await client.get("/targets", headers=someone)).status_code == 200
        await send_audit_trail()
        await send_audit_trail()
        events = await there.events()
        assert "user.create" in [e["action"] for e in events]
        assert not [e for e in events if e["action"].endswith(".view")]
        seqs = [e["seq"] for e in events]
        assert seqs == sorted(set(seqs))
        assert events[0]["person"] == "admin" and events[0]["company"]
        now = await shown(client, admin, receiver)
        assert now["last_sent_at"] and now["waiting"] == 0 and now["last_problem"] is None


async def test_what_was_missed_is_sent_later(client, admin, make_user):
    async with LogServer() as there:
        there.rude = True
        receiver = await add(client, admin, there.port)
        await make_user(f"siem-{tag()}")
        await send_audit_trail()
        now = await shown(client, admin, receiver)
        assert "could not be reached" in now["last_problem"] and now["waiting"] >= 2
        assert await send_audit_trail() == 0  # not at once again

        # Someone is told, once, when it lasts.
        await run_sql(
            "UPDATE notify.log_receivers SET failing_since = NOW() - INTERVAL '20 minutes'"
        )
        for _ in range(2):
            await due()
            await send_audit_trail()
        mine = (await client.get("/notifications", headers=admin)).json()["data"]
        assert len([n for n in mine if receiver["name"] in n["title"]]) == 1

        there.rude = False
        await due()
        await send_audit_trail()
        actions = [e["action"] for e in await there.events()]
        assert actions[0] == "log_receiver.create" and "user.create" in actions
        assert "log_receiver.failing" in actions
        now = await shown(client, admin, receiver)
        assert now["last_problem"] is None and now["failing_since"] is None
        await send_audit_trail()
        assert (await there.events())[-1]["action"] == "log_receiver.recovered"


async def test_tls_checks_the_certificate(client, admin):
    cert = make_cert("127.0.0.1")
    async with LogServer(cert) as there:
        receiver = await add(client, admin, there.port, transport="tls")
        test = f"/log-receivers/{receiver['id']}/test"
        said = (await client.post(test, headers=admin)).json()["data"]
        assert not said["ok"] and "not trusted" in said["problem"] and not there.got
        await add(client, admin, there.port, 422, transport="tls", ca_pem="nonsense")
        await add(
            client,
            admin,
            there.port,
            200,
            receiver["id"],
            name=receiver["name"],
            transport="tls",
            ca_pem=cert.cert_pem,
            format="cef",
            counted=True,
        )
        assert (await client.post(test, headers=admin)).json()["data"]["ok"]
        await asyncio.sleep(0.1)
        length, message = there.got.split(b" ", 1)
        assert int(length) == len(message)
        assert re.match(rb"<110>\w{3} [ \d]\d [\d:]{8} \S+ CEF:0\|PAMX\|PAMX\|", message)
        assert b"log_receiver.test" in message


async def test_udp_and_the_whole_trail(client, admin):
    got = []

    class Datagrams(asyncio.DatagramProtocol):
        def datagram_received(self, data, _) -> None:
            got.append(data)

    loop = asyncio.get_running_loop()
    way, _ = await loop.create_datagram_endpoint(Datagrams, local_addr=("127.0.0.1", 0))
    try:
        port = way.get_extra_info("sockname")[1]
        await add(client, admin, port, transport="udp", format="leef", from_start=True)
        await send_audit_trail()
        await asyncio.sleep(0.2)
    finally:
        way.close()
    assert b"LEEF:1.0|PAMX|PAMX|" in got[0] and b"seq=1\t" in got[0]


async def test_only_who_may_see_the_trail(client, admin, make_user):
    headers = await make_user(f"siem-{tag()}")
    assert (await client.get("/log-receivers", headers=headers)).status_code == 403
    await add(client, admin, 514, 422, host="bad host")
    first = await add(client, admin, 514)
    await add(client, admin, 514, 409, name=first["name"].upper())
    path = f"/log-receivers/{first['id']}"
    assert (await client.delete(path, headers=admin)).status_code == 200
    assert (await client.delete(path, headers=admin)).status_code == 404
