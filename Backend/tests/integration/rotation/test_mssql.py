"""The SQL Server driver, against a small simulated server (its real login protocol and TLS;
the statements are only recognised, not run). A real server has not been tried."""

from __future__ import annotations

import logging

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
from src.rotation.drivers.mssql import MssqlDriver
from tests.integration.rotation.fake_mssql import FakeMssql
from tests.integration.rotation.tls_lab import TlsLab
from tests.tls_support import make_cert

pytestmark = pytest.mark.asyncio(loop_scope="session")

START = "Start-Passw0rd-1x"  # gitleaks:allow
NEW = "Next-'Passw0rd'-2y"  # gitleaks:allow
SA = "Admin-Passw0rd-9z"  # gitleaks:allow
driver = MssqlDriver()


@pytest.fixture(scope="module")
def cert():
    return make_cert("sql")


@pytest.fixture
def lab(client, admin):
    settings = get_settings()
    settings.rotation_enabled = True
    yield TlsLab(client, admin)
    settings.rotation_enabled = False


def _server(cert) -> FakeMssql:
    return FakeMssql(cert, {"app": START, "o'x]y": START, "sa": SA})


def _ctx() -> DriverContext:
    return DriverContext(Transcript([]), connect_timeout=5, command_timeout=5)


def _target(port: int, cert) -> TargetRef:
    return TargetRef(
        "t", "sql", "127.0.0.1", port, "mssql", "db", None,
        pinned_tls_pem=cert and cert.cert_pem, pinned_tls_fingerprint=cert and cert.fingerprint,
    )  # fmt: skip


async def _verify(server: FakeMssql, cert, name: str = "app", password: str = START):
    return await driver.verify(_target(server.port, cert), AccountRef("a", name), password, _ctx())


async def _change(server: FakeMssql, cert, name: str, by: Credential, current: str | None):
    ctx = _ctx()
    session = await driver.connect(_target(server.port, cert), by, ctx)
    try:
        account = AccountRef("a", name)
        if current is None:
            result = await driver.reconcile(session, account, NEW, ctx)
        else:
            result = await driver.change(session, account, current, NEW, ctx)
    finally:
        await session.close()
    kept = f"{result.detail}{result.transcript}"
    assert not [s for s in (NEW, START, SA) if s in kept]
    return result


async def test_a_login_goes_only_through_the_pinned_certificate(cert):
    other = make_cert("someone else")
    async with _server(cert) as server:
        pem, shown = await driver.fetch_certificate("127.0.0.1", server.port, 5)
        assert (pem.strip(), shown) == (cert.cert_pem.strip(), cert.fingerprint)
        assert (await _verify(server, cert)).ok
        refused = await _verify(server, cert, password="Wrong-Passw0rd-1")  # gitleaks:allow
        assert refused.outcome == Outcome.AUTH_FAILED, refused
        server.logins.clear()
        wrong = await _verify(server, other)
        assert (wrong.outcome, wrong.identity) == (Outcome.HOST_KEY_MISMATCH, Identity.TLS)
        assert wrong.presented_fingerprint == cert.fingerprint
        assert (await _verify(server, None)).outcome == Outcome.REFUSED
        assert not server.logins


async def test_an_expired_certificate_and_a_server_without_tls_get_no_login():
    old = make_cert("sql", expired=True)
    async with _server(old) as server:
        result = await _verify(server, old)
        assert result.outcome == Outcome.REFUSED and "expired" in result.detail, result
        assert not server.logins
    async with _server(None) as server:
        assert (await _verify(server, old)).outcome == Outcome.CHANNEL_UNAVAILABLE
        assert not server.logins
        port = server.port
    gone = await driver.verify(_target(port, old), AccountRef("a", "app"), START, _ctx())
    assert gone.outcome == Outcome.UNREACHABLE, gone


@pytest.mark.parametrize("name", ["app", "o'x]y"])
async def test_a_login_changes_its_own_password_and_an_admin_resets_a_lost_one(cert, name, caplog):
    caplog.set_level(logging.DEBUG)
    async with _server(cert) as server:
        result = await _change(server, cert, name, Credential(name, START), START)
        assert result.ok and server.users[name] == NEW, result
        assert "OLD_PASSWORD" in server.statements[-1]
        server.users[name] = "Unknown-Passw0rd-3"  # gitleaks:allow
        result = await _change(server, cert, name, Credential("sa", SA), None)
        assert result.ok and server.users[name] == NEW, result
        assert "OLD_PASSWORD" not in server.statements[-1]
        assert (await _verify(server, cert, name, NEW)).ok
    logged = "".join(r.getMessage() for r in caplog.records)
    assert "Passw0rd" not in logged and "ALTER LOGIN" not in logged


async def test_what_could_not_work_changes_nothing(cert):
    async with _server(cert) as server:
        server.windows.add("CORP\\svc")
        sa, before = Credential("sa", SA), dict(server.users)
        missing = await _change(server, cert, "nobody", sa, None)
        assert "no login nobody" in missing.detail
        windows = await _change(server, cert, "CORP\\svc", sa, None)
        assert "Active Directory" in windows.detail
        helper = await _change(server, cert, "sa", Credential("app", START), None)
        server.refuses = (15118, "Password validation failed. It is not complex enough.")
        weak = await _change(server, cert, "app", Credential("app", START), START)
        assert "not complex enough" in weak.detail
        for result in (missing, windows, helper, weak):
            assert result.outcome == Outcome.REJECTED_BY_DEVICE, result
        assert server.users == before


async def test_a_lost_answer_is_unclear_and_a_blocked_login_says_why(cert):
    async with _server(cert) as server:
        server.drops = "after"
        result = await _change(server, cert, "app", Credential("app", START), START)
        assert result.outcome == Outcome.AMBIGUOUS and server.users["app"] == NEW
        server.says["app"] = (18487, "The password of the account has expired.")
        with pytest.raises(DriverError) as caught:
            await driver.connect(_target(server.port, cert), Credential("app", NEW), _ctx())
        result = caught.value.result
        assert result.outcome == Outcome.REJECTED_BY_DEVICE and "expired" in result.detail


async def test_the_logins_are_listed(cert):
    async with _server(cert) as server:
        session = await driver.connect(_target(server.port, cert), Credential("sa", SA), _ctx())
        found = await driver.list_accounts(session, _ctx())
        await session.close()
        assert {(f.username, f.privileged) for f in found} == {
            ("app", False), ("o'x]y", False), ("sa", True),
        }  # fmt: skip


async def test_a_job_changes_a_login_end_to_end(lab, cert):
    async with _server(cert) as server:
        box = await lab.box("mssql", "db", server.port, pin=cert.fingerprint)
        account = await lab.login(box, "app", START)
        lab.secrets.add(START)
        job = await lab.go(account)
        assert (job["status"], job["verify_result"]) == ("succeeded", "verified"), job
        assert server.users["app"] == await lab.current(account["id"]) != START
