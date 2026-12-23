"""The MySQL and MariaDB driver.

The login and its TLS rules run against a small fake server. The password changes run
against real servers, when WARDX_TEST_MYSQL names them (``mysql=host:port,mariadb=host:port``,
root password in WARDX_TEST_MYSQL_ROOT); GitHub's tests start both.
"""

from __future__ import annotations

import contextlib
import os
import socket
import struct
import threading
import time

import pymysql
import pytest

from src.rotation.drivers.base import (
    AccountRef,
    Credential,
    DriverContext,
    DriverError,
    Identity,
    Outcome,
    TargetRef,
    Transcript,
)
from src.rotation.drivers.mysql import MysqlDriver
from tests.integration.safes_support import tag
from tests.tls_support import make_cert, server_context

pytestmark = pytest.mark.asyncio(loop_scope="session")

START = "Start-Passw0rd-1x"  # gitleaks:allow
NEW = "Next-Passw0rd%-2y"  # gitleaks:allow
driver = MysqlDriver()


def _ctx() -> DriverContext:
    return DriverContext(Transcript([]), connect_timeout=5, command_timeout=5)


def _target(port: int, pem: str | None, fingerprint: str | None, host="127.0.0.1") -> TargetRef:
    return TargetRef(
        "t", "db", host, port, "mysql", "db", None, pinned_tls_pem=pem,
        pinned_tls_fingerprint=fingerprint,
    )  # fmt: skip


class FakeMysql:
    """Greets like MySQL, switches to TLS when it has a certificate, refuses every login."""

    def __init__(self, cert=None) -> None:
        self.context = server_context(cert) if cert else None
        self.in_clear = bytearray()
        self.logins = bytearray()

    async def __aenter__(self) -> FakeMysql:
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port = self._listener.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()
        return self

    async def __aexit__(self, *_) -> None:
        # Closing alone leaves the port open on Linux while a thread waits in accept().
        with contextlib.suppress(OSError):
            self._listener.shutdown(socket.SHUT_RDWR)
        self._listener.close()

    def _accept(self) -> None:
        while True:
            try:
                conn, _ = self._listener.accept()
            except OSError:
                return
            conn.settimeout(5)
            try:
                self._serve(conn)
            except OSError:  # the client left, as it does over a certificate it refuses
                pass
            finally:
                conn.close()

    def _serve(self, conn: socket.socket) -> None:
        def packet(body: bytes, seq: int) -> bytes:
            return len(body).to_bytes(3, "little") + bytes([seq]) + body

        caps = 0x0008A200 | (0x0800 if self.context else 0)
        greeting = b"\x0a8.4.0\0" + struct.pack("<I", 7) + b"A" * 8 + b"\0"
        greeting += struct.pack("<H", caps & 0xFFFF) + b"\x2d" + struct.pack("<H", 2)
        greeting += struct.pack("<H", caps >> 16) + bytes([21]) + b"\0" * 10 + b"B" * 12 + b"\0"
        conn.sendall(packet(greeting + b"mysql_native_password\0", 0))
        if self.context is None:
            self.in_clear += conn.recv(1024)
            return
        want = 36  # the TLS request, nothing more
        while want:
            got = conn.recv(want)
            if not got:
                return
            self.in_clear += got
            want -= len(got)
        with self.context.wrap_socket(conn, server_side=True) as tls:
            login = tls.recv(4096)
            if login:
                self.logins += login
                tls.sendall(packet(b"\xff" + struct.pack("<H", 1045) + b"#28000Denied", 3))


async def _outcome(target: TargetRef, name: str = "app"):
    return await driver.verify(target, AccountRef("a", name), START, _ctx())


async def test_a_login_goes_only_through_the_pinned_certificate():
    cert, other = make_cert("db"), make_cert("someone else")
    async with FakeMysql(cert) as server:
        pem, shown = await driver.fetch_certificate("127.0.0.1", server.port, 5)
        assert shown == cert.fingerprint
        refused = await _outcome(_target(server.port, pem, shown))
        assert refused.outcome == Outcome.AUTH_FAILED, refused
        assert b"app\0" in server.logins and b"app" not in server.in_clear

        server.logins.clear()
        wrong = await _outcome(_target(server.port, other.cert_pem, other.fingerprint))
        assert (wrong.outcome, wrong.identity) == (Outcome.HOST_KEY_MISMATCH, Identity.TLS)
        assert wrong.presented_fingerprint == cert.fingerprint
        assert (await _outcome(_target(server.port, None, None))).outcome == Outcome.REFUSED
        assert not server.logins


async def test_an_expired_pinned_certificate_is_refused():
    cert = make_cert("db", expired=True)
    async with FakeMysql(cert) as server:
        result = await _outcome(_target(server.port, cert.cert_pem, cert.fingerprint))
        assert result.outcome == Outcome.REFUSED and "expired" in result.detail, result
        assert not server.logins


async def test_a_server_without_tls_gets_no_login():
    cert = make_cert("db")
    async with FakeMysql() as server:
        result = await _outcome(_target(server.port, cert.cert_pem, cert.fingerprint))
        assert result.outcome == Outcome.CHANNEL_UNAVAILABLE, result
        assert not server.in_clear


async def test_no_server_is_unreachable():
    cert = make_cert("db")
    async with FakeMysql(cert) as server:
        port = server.port
    result = await _outcome(_target(port, cert.cert_pem, cert.fingerprint))
    assert result.outcome == Outcome.UNREACHABLE, result


# ── Real servers ──

SERVERS = dict(s.split("=") for s in os.environ.get("WARDX_TEST_MYSQL", "").split(",") if s)
ROOT = os.environ.get("WARDX_TEST_MYSQL_ROOT", "")


class Real:
    def __init__(self, kind: str) -> None:
        self.kind = kind
        self.host, port = SERVERS[kind].split(":")
        self.port = int(port)

    def sql(self, statement: str, *args) -> tuple:
        deadline = time.monotonic() + 90  # the container may still be starting
        while True:
            try:
                conn = pymysql.connect(
                    host=self.host, port=self.port, user="root", password=ROOT, ssl={"ca": None}
                )
                break
            except pymysql.err.OperationalError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(1)
        with conn, conn.cursor() as cursor:
            cursor.execute(statement, args or None)
            return cursor.fetchall()

    async def target(self) -> TargetRef:
        self.sql("SELECT 1")
        pem, shown = await driver.fetch_certificate(self.host, self.port, 10)
        return _target(self.port, pem, shown, self.host)

    def user(self, extra: str = "", host: str = "%") -> str:
        name = f"app-{tag()}"
        self.sql(f"CREATE USER %s@%s IDENTIFIED BY %s {extra}", name, host, START)
        return name

    def plugin(self, name: str) -> str:
        return self.sql("SELECT plugin FROM mysql.user WHERE User=%s", name)[0][0]


@pytest.fixture(params=["mysql", "mariadb"])
def real(request) -> Real:
    if request.param not in SERVERS:
        pytest.skip(f"no {request.param} server (WARDX_TEST_MYSQL)")
    return Real(request.param)


async def _change(target, name: str, by: Credential, current: str | None):
    ctx = _ctx()
    session = await driver.connect(target, by, ctx)
    try:
        account = AccountRef("a", name)
        if current is None:
            result = await driver.reconcile(session, account, NEW, ctx)
        else:
            result = await driver.change(session, account, current, NEW, ctx)
    finally:
        await session.close()
    kept = f"{result.detail}{result.transcript}"
    assert NEW not in kept and START not in kept and ROOT not in kept
    return result


async def _works(target, name: str, password: str) -> bool:
    result = await driver.verify(target, AccountRef("a", name), password, _ctx())
    assert result.outcome in (Outcome.OK, Outcome.AUTH_FAILED), result
    return result.ok


async def test_a_user_changes_its_own_password(real):
    target, name = await real.target(), real.user()
    before = real.plugin(name)
    result = await _change(target, name, Credential(name, START), START)
    assert result.ok, result
    assert await _works(target, name, NEW) and not await _works(target, name, START)
    assert real.plugin(name) == before


async def test_a_server_that_asks_for_the_current_password_gets_it(real):
    if real.kind != "mysql":
        pytest.skip("MySQL only")
    target, name = await real.target(), real.user("PASSWORD REQUIRE CURRENT")
    assert (await _change(target, name, Credential(name, START), START)).ok
    assert await _works(target, name, NEW)


async def test_another_user_resets_a_lost_password(real):
    target, name = await real.target(), real.user()
    before = real.plugin(name)
    result = await _change(target, name, Credential("root", ROOT), None)
    assert result.ok, result
    assert await _works(target, name, NEW) and real.plugin(name) == before


async def test_what_could_not_work_changes_nothing(real):
    target, root = await real.target(), Credential("root", ROOT)
    missing = await _change(target, "nobody-here", root, None)
    assert missing.outcome == Outcome.REJECTED_BY_DEVICE and "no user" in missing.detail
    name = real.user()
    real.sql("CREATE USER %s@'10.9.9.9' IDENTIFIED BY %s", name, START)
    twice = await _change(target, name, root, None)
    assert "2 hosts" in twice.detail and await _works(target, name, START)
    helper = Credential(real.user(), START)
    assert (await _change(target, name, helper, None)).outcome == Outcome.REJECTED_BY_DEVICE
    real.sql("SET GLOBAL read_only = 1")
    try:
        replica = await _change(target, name, Credential(name, START), START)
    finally:
        real.sql("SET GLOBAL read_only = 0")
    assert "read-only" in replica.detail and await _works(target, name, START)


async def test_the_users_of_a_server_are_listed(real):
    target, name = await real.target(), real.user()
    session = await driver.connect(target, Credential("root", ROOT), _ctx())
    try:
        found = {a.username: a for a in await driver.list_accounts(session, _ctx())}
    finally:
        await session.close()
    assert found["root"].privileged and not found[name].privileged
    assert found[name].detail == "from %"
    assert not [n for n in found if n.startswith(("mysql.", "mariadb."))]


async def test_an_unknown_login_is_refused(real):
    with pytest.raises(DriverError) as failed:
        await driver.connect(await real.target(), Credential("nobody-here", START), _ctx())
    assert failed.value.result.outcome == Outcome.AUTH_FAILED
