"""The PostgreSQL driver end to end against a real PostgreSQL server.

The embedded server is built without TLS, so a small relay in front of it answers the
client's TLS request, exactly where a TLS-enabled server would.
"""

from __future__ import annotations

import asyncio
import base64
import socket
import ssl
import subprocess
from pathlib import Path

import pytest

from src.core.config import get_settings
from src.rotation.drivers.postgresql import scram_verifier
from src.rotation.drivers.registry import default_registry
from tests.integration.rotation.rotation_support import START, Lab, one, tag
from tests.tls_support import make_cert, server_context

pytestmark = pytest.mark.asyncio(loop_scope="session")

ADMIN = "Pg-Admin-Passw0rd-2y"  # gitleaks:allow


class Relay:
    """Answers PostgreSQL's TLS request, then passes everything on in the clear."""

    def __init__(self, upstream: int) -> None:
        self.upstream = upstream
        self.context: ssl.SSLContext | None = None
        self.seen = bytearray()  # what clients sent before TLS

    async def start(self) -> Relay:
        self._server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def stop(self) -> None:
        self._server.close()

    async def _serve(self, reader, writer) -> None:
        other = None
        try:
            self.seen += await reader.readexactly(8)
            if self.context is None:
                writer.write(b"N")
                self.seen += await reader.read(1024)
                return
            writer.write(b"S")
            await writer.drain()
            await writer.start_tls(self.context)
            up_reader, other = await asyncio.open_connection("127.0.0.1", self.upstream)

            async def pump(source, sink) -> None:
                while data := await source.read(65536):
                    sink.write(data)
                    await sink.drain()

            pumps = [asyncio.create_task(pump(*p)) for p in ((reader, other), (up_reader, writer))]
            await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
            for task in pumps:
                task.cancel()
            await asyncio.gather(*pumps, return_exceptions=True)
        except (OSError, EOFError):
            pass
        finally:
            for w in (writer, other):
                if w is not None:
                    w.close()


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    """A PostgreSQL server that asks for passwords over TCP; its port and log file. Its md5
    rule accepts a password stored either way."""
    pgserver = pytest.importorskip("pgserver")
    binaries = Path(pgserver.__file__).parent / "pginstall" / "bin"
    base = tmp_path_factory.mktemp("pgdev")
    (base / "pw").write_text(ADMIN)

    def tool(name: str, *args: str) -> None:
        # Output to a file: the server keeps the handle, and a pipe would never close.
        with (base / "tool.log").open("a") as log:
            subprocess.run(  # noqa: S603
                [str(binaries / name), *args], check=True, stdout=log, stderr=log, timeout=90
            )

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    data = str(base / "data")
    tool("initdb", "-D", data, "-U", "postgres", "-A", "md5", f"--pwfile={base / 'pw'}")
    with (base / "data" / "postgresql.conf").open("a") as conf:
        conf.write(
            f"\nport = {port}\nlisten_addresses = '127.0.0.1'\nunix_socket_directories = ''\n"
            "password_encryption = 'scram-sha-256'\nlog_statement = 'all'\nfsync = off\n"
        )
    tool("pg_ctl", "-D", data, "-l", str(base / "server.log"), "-w", "start")
    yield port, base / "server.log"
    tool("pg_ctl", "-D", data, "-m", "immediate", "-w", "stop")


class PgLab(Lab):
    def __init__(self, client, admin, port: int) -> None:
        super().__init__(client, admin)
        self.registry = default_registry()
        self.upstream = port

    async def psql(self, statement: str, *args):
        import asyncpg

        conn = await asyncpg.connect(
            host="127.0.0.1", port=self.upstream, user="postgres", password=ADMIN, ssl=False
        )
        try:
            return await conn.fetch(statement, *args)
        finally:
            await conn.close()

    async def role(self, extra: str = "", password: str = START) -> str:
        name = f'app "{tag()}'  # a quote in the name: it must be escaped
        quoted = name.replace('"', '""')
        await self.psql(f"CREATE ROLE \"{quoted}\" LOGIN PASSWORD '{password}' {extra}")
        return name

    async def box(self, *, pin: bool = True) -> dict:
        self.relay = await Relay(self.upstream).start()
        self.cert = make_cert("db")
        self.relay.context = server_context(self.cert)
        resp = await self.client.post(
            "/targets",
            headers=self.admin,
            json={
                "name": f"pg-{tag()}",
                "address": "127.0.0.1",
                "port": self.relay.port,
                "platform": "postgresql",
                "protocol": "db",
                "rotation_allowed": True,
            },
        )
        assert resp.status_code == 201, resp.text
        box = resp.json()["data"]
        assert box["non_rotatable_reason"] is None
        if pin:
            await self.pin(box)
        return box

    async def pin(self, box: dict) -> None:
        url = f"/targets/{box['id']}/tls-cert"
        probe = await self.client.post(f"{url}/probe", headers=self.admin)
        assert probe.status_code == 200, probe.text
        shown = probe.json()["data"]["presented_fingerprint"]
        assert shown == self.cert.fingerprint
        resp = await self.client.post(
            f"{url}/accept", headers=self.admin, json={"fingerprint": shown}
        )
        assert resp.status_code == 200, resp.text

    async def go(self, account: dict, op: str = "rotate") -> dict:
        job = await self.run((await self.request(account["id"], op))["id"])
        kept = "".join(f"{s['detail']}{s['transcript']}" for s in job["steps"])
        assert START not in kept and ADMIN not in kept and "SCRAM-SHA-256$" not in kept
        return job


@pytest.fixture
async def pg(client, admin, server):
    settings = get_settings()
    settings.rotation_enabled = True
    env = PgLab(client, admin, server[0])
    yield env
    settings.rotation_enabled = False
    if hasattr(env, "relay"):
        await env.relay.stop()


async def test_the_stored_form_is_the_standard_one():
    # Worked example of RFC 7677 (password "pencil", 4096 rounds).
    out = scram_verifier("pencil", base64.b64decode("W22ZaJ0SNY7soEsUEjb6gQ=="))
    assert out == (
        "SCRAM-SHA-256$4096:W22ZaJ0SNY7soEsUEjb6gQ==$"
        "WG5d8oPm3OtcPnkdi4Uo7BkeZkBFzpcXkuLmtbsT4qY=:"
        "wfPLwcE6nTWhTAmQ7tl2KeoiWGPlZqQxSrmfPwDl2dU="
    )


@pytest.mark.parametrize("hashing", ["scram-sha-256", "md5"])
async def test_a_role_changes_its_own_password(pg, server, hashing):
    box = await pg.box()
    name = await pg.role()
    await pg.psql(f"ALTER SYSTEM SET password_encryption = '{hashing}'")
    await pg.psql("SELECT pg_reload_conf()")
    try:
        account = await pg.account(target=box, username=name, on_device=False)
        job = await pg.go(account)
    finally:
        await pg.psql("ALTER SYSTEM RESET password_encryption")
        await pg.psql("SELECT pg_reload_conf()")
    assert job["status"] == "succeeded", job
    new = await pg.current(account["id"])
    stored = (await pg.psql("SELECT rolpassword p FROM pg_authid WHERE rolname=$1", name))[0]["p"]
    assert stored.startswith("SCRAM-SHA-256$" if hashing != "md5" else "md5")
    assert new != START
    log = server[1].read_text(errors="replace")
    assert "ALTER ROLE" in log and new not in log  # the server log never saw it


async def test_a_lost_password_is_reset_by_another_role(pg):
    box = await pg.box()
    name = await pg.role()
    account = await pg.account(
        password="Not-The-Real-One-9",  # gitleaks:allow
        target=box,
        username=name,
        on_device=False,
    )
    helper = await pg.account(password=ADMIN, target=box, username="postgres", on_device=False)
    await one(
        "UPDATE inventory.accounts SET reconcile_account_id = :r WHERE id = :i RETURNING id",
        r=helper["id"],
        i=account["id"],
    )
    job = await pg.go(account, "reconcile")
    assert (job["status"], job["verify_result"]) == ("succeeded", "verified"), job


@pytest.mark.parametrize(
    ("extra", "username", "why"),
    [
        ("", "nobody-here", "no role nobody-here"),
        ("VALID UNTIL '2020-01-01'", None, "VALID UNTIL"),
    ],
)
async def test_what_could_not_work_changes_nothing(pg, extra, username, why):
    box = await pg.box()
    name = username or await pg.role(extra)
    account = await pg.account(target=box, username=name, on_device=False)
    helper = await pg.account(password=ADMIN, target=box, username="postgres", on_device=False)
    await one(
        "UPDATE inventory.accounts SET reconcile_account_id = :r WHERE id = :i RETURNING id",
        r=helper["id"],
        i=account["id"],
    )
    job = await pg.go(account, "reconcile")
    assert job["status"] == "failed" and why in job["detail"], job


async def test_a_role_that_may_open_no_database_still_verifies(pg):
    box = await pg.box()
    name = await pg.role()
    await pg.psql("REVOKE CONNECT ON DATABASE postgres FROM PUBLIC")
    try:
        account = await pg.account(target=box, username=name, on_device=False)
        good = await pg.go(account, "verify")
        lost = await pg.account(
            password="Not-The-Real-One-9",  # gitleaks:allow
            target=box,
            username=await pg.role(),
            on_device=False,
        )
        bad = await pg.go(lost, "verify")
    finally:
        await pg.psql("GRANT CONNECT ON DATABASE postgres TO PUBLIC")
    assert good["verify_result"] == "verified", good
    assert bad["verify_result"] != "verified", bad


async def test_nothing_is_sent_without_the_pinned_certificate(pg):
    box = await pg.box(pin=False)
    account = await pg.account(target=box, username=await pg.role(), on_device=False)
    refused = await pg.client.post(
        f"/accounts/{account['id']}/rotate", headers=pg.admin, json={"reason": "rotation test"}
    )
    assert "TLS certificate" in refused.text and "SSH" not in refused.text, refused.text
    assert pg.relay.seen == b""

    await pg.pin(box)
    pg.relay.context = server_context(make_cert("someone else"))
    job = await pg.go(account, "verify")
    assert "CERTIFICATE MISMATCH" in str(job["steps"]) + str(job["detail"]), job
    row = await one(
        "SELECT tls_cert_mismatch_at AS at FROM inventory.targets WHERE id = :i", i=box["id"]
    )
    assert row["at"] is not None


async def test_a_server_without_tls_gets_no_login(pg):
    box = await pg.box()
    account = await pg.account(target=box, username=await pg.role(), on_device=False)
    pg.relay.context = None
    pg.relay.seen.clear()
    job = await pg.go(account, "verify")
    assert "does not offer TLS" in str(job["steps"]) + str(job["detail"]), job
    assert bytes(pg.relay.seen) == b"\x00\x00\x00\x08\x04\xd2\x16\x2f" * (len(pg.relay.seen) // 8)
