"""Sites: targets reached through an engine, which here is a real OpenSSH client."""

from __future__ import annotations

import asyncio
import uuid

import asyncssh
import pytest

from src.core.config import get_settings
from src.core.tenant import DEFAULT_TENANT_ID
from src.dependencies.sites import watch_sites
from src.gateway.relay import Relay
from src.transport import network_scan, sites
from tests.integration.rotation.network_lab import ADMIN
from tests.integration.rotation.rotation_support import sql
from tests.integration.rotation.test_windows import FakeWindows
from tests.integration.site_engine import SiteLab, needs_ssh
from tests.integration.test_gateway import _connect, _read_until

pytestmark = [pytest.mark.asyncio(loop_scope="session"), needs_ssh]


@pytest.fixture
async def site(client, admin, gateway, tmp_path):
    lab = await SiteLab(client, admin, gateway, tmp_path).create()
    yield lab
    await lab.hang_up()


async def test_a_password_is_changed_through_an_engine(netlab, site):
    box = await netlab.boot(FakeWindows)
    account = await netlab.login()
    await netlab.helped_by(account, "pamxadmin", ADMIN)
    await site.move(netlab.box["id"])
    job = await netlab.rotate(account)
    assert job["status"] != "succeeded" and "no engine" in job["detail"], job

    await site.dial()
    seen = await site.online()
    assert seen["target_count"] == 1 and seen["engines"][0]["remote_address"] == "127.0.0.1"
    job = await netlab.rotate(account)
    assert job["status"] == "succeeded", job
    assert box.users["netadmin"] == await netlab.current(account["id"])
    probe = await site.call("POST", f"/targets/{netlab.box['id']}/host-key/probe")
    assert probe["presented_fingerprint"] == box.key.get_fingerprint("sha256"), probe

    # Its machine may limit where PAMX gets to: ssh refuses the rest itself.
    await site.hang_up()
    await site.online(False)
    await site.dial("PermitRemoteOpen=127.0.0.1:1")
    await site.online()
    probe = await netlab.client.post(
        f"/targets/{netlab.box['id']}/host-key/probe", headers=netlab.admin
    )
    assert probe.status_code == 409, probe.text


async def test_a_session_opens_through_an_engine(gateway, lab, device, client, admin, site):
    target = lab["target"]["id"] if "target" in lab else None
    if target is None:
        found = await site.call("GET", "/targets?search=fake-rtr")
        target = found[0]["id"]
    await site.move(target)
    login = ("netops1%netadmin%fake-rtr", "User-Passw0rd-netops1")
    try:
        conn = await _connect(gateway, *login)
        proc = await conn.create_process(term_type="xterm")
        assert "no engine" in await _read_until(proc.stdout, "no engine")
        conn.close()
        await site.dial()
        await site.online()
        conn = await _connect(gateway, *login)
        proc = await conn.create_process(term_type="xterm", term_size=(100, 30))
        await _read_until(proc.stdout, "fake-rtr# ")
        proc.stdin.write("show version\r")
        assert "FakeOS 1.0" in await _read_until(proc.stdout, "FakeOS")
        # The way in is gone in the middle of a session: so is the session.
        await site.hang_up()
        async with asyncio.timeout(10):
            await proc.wait()
        conn.close()
    finally:
        await sql("UPDATE inventory.targets SET site_id = NULL WHERE id = :i", i=target)


async def test_who_may_be_an_engine(gateway, site, lab):
    async def attempt(user: str, key=site.key):
        return await asyncssh.connect(
            "127.0.0.1", gateway.port, username=user, client_keys=[key], known_hosts=None,
            agent_path=None, config=None, preferred_auth="publickey",
        )  # fmt: skip

    login = site.setup["login"]
    other = asyncssh.generate_private_key("ssh-ed25519")
    for user, key in ((login, other), (f"nobody/{login}", site.key), ("netops1", site.key),
                      ("engine." + "0" * 36, site.key)):  # fmt: skip
        with pytest.raises(asyncssh.PermissionDenied):
            await attempt(user, key)

    async with await attempt(login) as conn:  # an engine, but nothing else
        for ask in ({"command": "id"}, {"term_type": "xterm"}):
            assert (await conn.run(**ask, check=False)).exit_status == 1
        with pytest.raises(asyncssh.ChannelOpenError):
            await conn.open_connection("127.0.0.1", gateway.port)
    person = await _connect(gateway, "netops1%netadmin%fake-rtr", "User-Passw0rd-netops1")
    with pytest.raises(asyncssh.ChannelListenError):  # a person is no engine
        await person.forward_remote_port("localhost", 1080, "127.0.0.1", 1)
    person.close()

    await site.dial()
    await site.online()
    engine = site.site["engines"][0]["id"]
    await site.call("DELETE", f"/sites/{site.site['id']}/engines/{engine}")
    assert "No longer allowed" in await site.ended()
    for private in (site.key.export_private_key().decode(), "ssh-ed25519 AAAA-not-a-key"):
        await site.call(
            "POST", f"/sites/{site.site['id']}/engines", 422, name="x", public_key=private
        )


async def test_the_gateway_hands_connections_to_the_api_with_a_ticket(site, gateway):
    settings = get_settings().model_copy(
        update={"relay_host": "127.0.0.1", "relay_port": 0, "gateway_listen_host": "127.0.0.1"}
    )
    relay = Relay(settings)
    await relay.start()
    settings.relay_port = relay.port
    where = (DEFAULT_TENANT_ID, uuid.UUID(site.site["id"]))

    async def hello(reader, writer):
        writer.write(b"hello")
        writer.close()

    inside = await asyncio.start_server(hello, "127.0.0.1", 0)
    port = inside.sockets[0].getsockname()[1]
    try:
        with pytest.raises(sites.SiteOffline, match="no engine"):
            await sites._ask_gateway(settings, where, "127.0.0.1", port)
        await site.dial()
        await site.online()
        reader, writer = await sites._ask_gateway(settings, where, "127.0.0.1", port)
        assert await reader.read(-1) == b"hello"
        writer.close()

        # Several gateways: one is down, one has no engine of this site, one has.
        async def without(reader, writer):
            await reader.readline()
            writer.write(f"{sites.OFFLINE}\n".encode())
            writer.close()

        other = await asyncio.start_server(without, "127.0.0.1", 0)
        idle = other.sockets[0].getsockname()[1]
        several = settings.model_copy(
            update={"relay_host": f"127.0.0.1:1, 127.0.0.1:{idle}, 127.0.0.1"}
        )
        reader, writer = await sites._ask_gateway(several, where, "127.0.0.1", port)
        assert await reader.read(-1) == b"hello"
        writer.close()
        several.relay_host = f"127.0.0.1:1,127.0.0.1:{idle}"
        with pytest.raises(sites.SiteOffline, match="no engine"):
            await sites._ask_gateway(several, where, "127.0.0.1", port)
        several.relay_host = "127.0.0.1:1,127.0.0.1:2"
        with pytest.raises(sites.SiteOffline, match="no gateway"):
            await sites._ask_gateway(several, where, "127.0.0.1", port)
        other.close()

        ticket = sites.ticket(settings, where, "127.0.0.1", port)
        forged = ticket.replace(str(port).encode(), b"22")
        for sent, answer in ((ticket, b"ok\nhello"), (ticket, b""), (forged, b""), (b"\n", b"")):
            reader, writer = await asyncio.open_connection("127.0.0.1", relay.port)
            writer.write(sent)
            assert await reader.read(-1) == answer
            writer.close()
    finally:
        inside.close()
        relay.stop()


async def test_a_scan_of_a_site_reports_only_what_answers(site):
    async def greet(reader, writer):
        writer.write(b"SSH-2.0-OpenSSH_9.6\r\n")

    async def quiet(reader, writer):
        await reader.read(-1)

    servers = [await asyncio.start_server(f, "127.0.0.1", 0) for f in (greet, quiet)]
    ports = [s.sockets[0].getsockname()[1] for s in servers]
    site_id = uuid.UUID(site.site["id"])
    with pytest.raises(sites.SiteOffline):
        await network_scan.scan(["127.0.0.1"], ports, site_id)
    await site.dial()
    await site.online()
    found = await network_scan.scan(["127.0.0.1"], [*ports, 1], site_id)
    assert [(f.port, f.platform) for f in found] == [(ports[0], "linux")]
    for server in servers:
        server.close()


async def test_a_site_that_goes_quiet_raises_one_alert(site, netlab):
    async def alerts() -> list:
        return await sql(
            "SELECT acknowledged_at FROM security.alerts WHERE kind = 'site.offline' "
            "AND object_id = :i",
            i=site.site["id"],
        )

    await watch_sites()
    assert await alerts() == []  # it was never up
    await sql(
        "UPDATE inventory.site_engines SET last_seen_at = NOW() - INTERVAL '10 minutes' "
        "WHERE site_id = :i",
        i=site.site["id"],
    )
    await watch_sites()
    await watch_sites()
    assert [a["acknowledged_at"] for a in await alerts()] == [None]
    await site.dial()
    await site.online()
    await watch_sites()
    assert (await alerts())[0]["acknowledged_at"] is not None

    await netlab.boot(FakeWindows)
    await site.move(netlab.box["id"])
    await site.call("DELETE", f"/sites/{site.site['id']}", 409)
    await site.call("PATCH", f"/targets/{netlab.box['id']}", site_id=None)
    await site.call("DELETE", f"/sites/{site.site['id']}")
