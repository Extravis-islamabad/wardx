"""The Oracle driver. The TLS side runs against a real TLS server; what Oracle itself answers is a
stand-in at the edge of python-oracledb. A real database is tried only where WARDX_TEST_ORACLE is
set (host:port/service, with the certificate read from it)."""

from __future__ import annotations

import asyncio
import os
from types import SimpleNamespace

import oracledb
import pytest

from src.core.config import get_settings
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
from src.rotation.drivers.oracle import OracleDriver, stored_name
from tests.integration.rotation.rotation_support import START
from tests.integration.rotation.tls_lab import TlsLab
from tests.tls_support import make_cert, server_context

pytestmark = pytest.mark.asyncio(loop_scope="session")

NEW = "Next-Passw0rd-2y"  # gitleaks:allow
SYSTEM = "System-Passw0rd-9z"  # gitleaks:allow
driver = OracleDriver()


def _error(code: str, message: str = "") -> oracledb.DatabaseError:
    said = SimpleNamespace(full_code=code, message=f"{code}: {message}")
    return oracledb.DatabaseError(said)


class FakeOracle:
    """Users and their passwords, answering as python-oracledb does."""

    def __init__(self, monkeypatch, users: dict[str, str]) -> None:
        self.users = users
        self.admins = {"SYSTEM"}
        self.asked: list[dict] = []
        self.statements: list[str] = []
        self.login_error: str | None = None
        self.change_error: str | None = None
        monkeypatch.setattr(oracledb, "connect_async", self.connect)

    async def connect(self, **asked):
        self.asked.append(asked)
        if self.login_error:
            raise _error(self.login_error)
        name = stored_name(asked["user"])
        if self.users.get(name) != asked["password"]:
            raise _error("ORA-01017", "invalid credential or not authorized; logon denied")
        return FakeConnection(self, name)


class FakeConnection:
    call_timeout = 0

    def __init__(self, server: FakeOracle, name: str) -> None:
        self.server, self.name = server, name

    def _set(self, name: str, new: str) -> None:
        if self.server.change_error:
            raise _error(self.server.change_error, "refused")
        self.server.users[name] = new

    async def changepassword(self, old: str, new: str) -> None:
        assert self.server.users[self.name] == old
        self._set(self.name, new)

    async def execute(self, sql: str) -> None:
        self.server.statements.append(sql)
        _, name, _, new, _ = sql.split('"')
        if self.name not in self.server.admins:
            raise _error("ORA-01031", "insufficient privileges")
        if name not in self.server.users:
            raise _error("ORA-01918", "user does not exist")
        self._set(name, new)

    async def fetchall(self, sql: str) -> list[tuple]:
        if self.name not in self.server.admins:
            raise _error("ORA-00942", "table or view does not exist")
        return [("APP", "OPEN", 0), ("Mixed", "OPEN", 1), ("OLD", "EXPIRED & LOCKED", 0)]

    async def close(self) -> None: ...


@pytest.fixture(scope="module")
def cert():
    return make_cert("oracle")


@pytest.fixture
def oracle(monkeypatch):
    return FakeOracle(monkeypatch, {"APP": START, "Mixed": START, "SYSTEM": SYSTEM})


@pytest.fixture
def lab(client, admin):
    settings = get_settings()
    settings.rotation_enabled = True
    yield TlsLab(client, admin)
    settings.rotation_enabled = False


@pytest.fixture
async def tls_server(cert):
    """Speaks TLS, then hangs up."""
    seen: list[bytes] = []

    async def serve(reader, writer) -> None:
        seen.append(await reader.read(1000))
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0, ssl=server_context(cert))
    yield server.sockets[0].getsockname()[1], seen
    server.close()


def _ctx() -> DriverContext:
    return DriverContext(Transcript([]), connect_timeout=5, command_timeout=5)


def _target(port: int, cert, database: str | None = "orclpdb1") -> TargetRef:
    return TargetRef(
        "t", "ora", "127.0.0.1", port, "oracle", "db", None,
        pinned_tls_pem=cert and cert.cert_pem, pinned_tls_fingerprint=cert and cert.fingerprint,
        database=database,
    )  # fmt: skip


async def _verify(cert, name: str = "app", password: str = START, **more):
    return await driver.verify(_target(2484, cert, **more), AccountRef("a", name), password, _ctx())


async def _change(cert, name: str, by: Credential, current: str | None):
    ctx = _ctx()
    session = await driver.connect(_target(2484, cert), by, ctx)
    result = await driver.change(session, AccountRef("a", name), current, NEW, ctx)
    assert not [s for s in (NEW, START, SYSTEM) if s in f"{result.detail}{result.transcript}"]
    return result


async def test_nothing_is_sent_past_another_certificate(tls_server, cert):
    port, seen = tls_server
    assert (await driver.fetch_certificate("127.0.0.1", port, 5))[1] == cert.fingerprint
    seen.clear()
    account = AccountRef("a", "app")
    wrong = await driver.verify(_target(port, make_cert("other")), account, START, _ctx())
    assert (wrong.outcome, wrong.identity) == (Outcome.HOST_KEY_MISMATCH, Identity.TLS)
    assert wrong.presented_fingerprint == cert.fingerprint
    assert not any(seen)
    # With the right one the conversation starts, and this server then hangs up.
    right = await driver.verify(_target(port, cert), account, START, _ctx())
    assert right.outcome == Outcome.UNREACHABLE and any(b"orclpdb1" in s for s in seen), right


async def test_signing_in(oracle, cert):
    assert (await _verify(cert)).ok
    asked = oracle.asked[-1]
    assert (asked["protocol"], asked["service_name"], asked["retry_count"]) == (
        "tcps",
        "orclpdb1",
        0,
    )
    refused = await _verify(cert, password="Wrong-Passw0rd-1")  # gitleaks:allow
    assert refused.outcome == Outcome.AUTH_FAILED
    for code, outcome, words in (
        ("ORA-28000", Outcome.REJECTED_BY_DEVICE, "is locked"),
        ("ORA-28001", Outcome.REJECTED_BY_DEVICE, "expired"),
        ("ORA-12514", Outcome.REJECTED_BY_DEVICE, "no service orclpdb1"),
        ("DPY-6005", Outcome.UNREACHABLE, ""),
    ):
        oracle.login_error = code
        result = await _verify(cert)
        assert result.outcome == outcome and words in result.detail, result
    oracle.login_error = None
    before = len(oracle.asked)
    assert "service name" in (await _verify(cert, database=None)).detail
    assert "SYS" in (await _verify(cert, name="sys")).detail
    assert (await _verify(None)).outcome == Outcome.REFUSED
    assert len(oracle.asked) == before


async def test_changing(oracle, cert):
    own = Credential("app", START)
    assert (await _change(cert, "app", own, START)).ok
    assert oracle.users["APP"] == NEW and oracle.statements == []
    system = Credential("system", SYSTEM)
    assert (await _change(cert, '"Mixed"', system, None)).ok
    assert oracle.users["Mixed"] == NEW
    assert "no user NOBODY" in (await _change(cert, "nobody", system, None)).detail
    assert "SYS" in (await _change(cert, "sys", system, None)).detail
    refused = await _change(cert, "system", Credential("app", NEW), None)
    assert refused.outcome == Outcome.REJECTED_BY_DEVICE and "may not change" in refused.detail
    oracle.change_error = "ORA-28007"
    assert (await _change(cert, "app", system, None)).outcome == Outcome.REJECTED_BY_DEVICE
    oracle.change_error = "DPY-4011"
    assert (await _change(cert, "app", system, None)).outcome == Outcome.AMBIGUOUS


async def test_listing(oracle, cert):
    ctx = _ctx()
    session = await driver.connect(_target(2484, cert), Credential("system", SYSTEM), ctx)
    found = await driver.list_accounts(session, ctx)
    assert [(f.username, f.privileged) for f in found] == [("APP", False), ('"Mixed"', True)]
    session = await driver.connect(_target(2484, cert), Credential("app", START), ctx)
    with pytest.raises(DriverError, match="may not list"):
        await driver.list_accounts(session, ctx)


async def test_rotation_from_the_console(lab, oracle, tls_server, cert, client, admin):
    port, _ = tls_server
    box = await lab.box("oracle", "db", port, pin=cert.fingerprint)
    account = await lab.login(box, "app")
    job = await lab.go(account)
    assert job["status"] == "failed" and "service name" in job["detail"]
    resp = await client.patch(f"/targets/{box['id']}", headers=admin, json={"database": "orclpdb1"})
    assert resp.status_code == 200 and resp.json()["data"]["database"] == "orclpdb1", resp.text
    assert (await lab.go(account))["status"] == "succeeded"
    assert oracle.users["APP"] == await lab.current(account["id"]) != START
    oracle.users["APP"] = "Changed-Elsewhere-5"  # gitleaks:allow
    await lab.helped_by(account, "system", SYSTEM)
    assert (await lab.go(account, "reconcile"))["status"] == "succeeded"
    assert oracle.users["APP"] == await lab.current(account["id"])
    bad = await client.patch(f"/targets/{box['id']}", headers=admin, json={"database": "a)(b"})
    assert bad.status_code == 422


@pytest.mark.skipif(not os.environ.get("WARDX_TEST_ORACLE"), reason="needs a real Oracle database")
async def test_on_a_real_database():
    where, _, service = os.environ["WARDX_TEST_ORACLE"].partition("/")
    host, port = where.rsplit(":", 1)
    pem, fingerprint = await driver.fetch_certificate(host, int(port), 10)
    target = TargetRef(
        "t", "ora", host, int(port), "oracle", "db", None,
        pinned_tls_pem=pem, pinned_tls_fingerprint=fingerprint, database=service,
    )  # fmt: skip
    system = Credential("system", os.environ["WARDX_TEST_ORACLE_SYSTEM"])
    account, ctx = AccountRef("a", "pamx_rot"), _ctx()
    session = await driver.connect(target, system, ctx)
    assert (await driver.reconcile(session, account, START, ctx)).ok
    assert "PAMX_ROT" in [f.username for f in await driver.list_accounts(session, ctx)]
    await session.close()
    assert (await driver.verify(target, account, START, ctx)).ok
    session = await driver.connect(target, Credential("pamx_rot", START), ctx)
    assert (await driver.change(session, account, START, NEW, ctx)).ok
    await session.close()
    assert (await driver.verify(target, account, NEW, ctx)).ok
    assert (await driver.verify(target, account, START, ctx)).outcome == Outcome.AUTH_FAILED
