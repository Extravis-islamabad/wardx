"""The SAP driver, against a stand-in for /sap/bc/soap/rfc. A real SAP system has not been
tried."""

from __future__ import annotations

from xml.etree import ElementTree

import pytest

from src.core.config import get_settings
from src.rotation.drivers.base import (
    AccountRef,
    Credential,
    DriverContext,
    Outcome,
    TargetRef,
    Transcript,
)
from src.rotation.drivers.sap import SapDriver
from tests.integration.rotation.fake_web import FakeWeb, HangUp
from tests.integration.rotation.rotation_support import START
from tests.integration.rotation.tls_lab import TlsLab
from tests.tls_support import make_cert

pytestmark = pytest.mark.asyncio(loop_scope="session")

NEW = "Next-Passw0rd-2y<&>"  # gitleaks:allow
ADMIN = "Admin-Passw0rd-9z<&>"  # gitleaks:allow
driver = SapDriver()


class No(Exception):
    pass


class FakeSap(FakeWeb):
    """Users: password, type, and whether the password is initial."""

    def __init__(self, cert) -> None:
        super().__init__(cert)
        self.users = {
            "SAPADM": [ADMIN, "A", False],
            "BUYER": [START, "A", False],
            "RFCUSER": [START, "S", False],
        }
        self.asked: list[str] = []
        self.already_changed: set[str] = set()
        self.active, self.page = True, False
        self.hang_up_at = self.refuse_own = None

    def answer(self, method, path, headers, body):
        assert method == "POST" and path == "/sap/bc/soap/rfc?sap-client=100"
        if not self.active:
            return 403, [], b"<html>Service cannot be reached</html>"
        name, password = self.basic(headers)
        user = self.users.get(name.upper())
        if user is None or user[0] != password:
            if self.page:
                return 200, [], b"<html><title>Logon failed</title></html>"
            return 401, [("WWW-Authenticate", "Basic")], b""
        call = ElementTree.fromstring(body)[0][0]  # noqa: S314 - from the driver under test
        function = call.tag.partition("}")[2]
        assert call.tag.startswith("{urn:sap-com:document:sap:rfc:functions}")
        self.asked.append(function)
        if self.hang_up_at == function:
            raise HangUp
        try:
            inside = getattr(self, function)(call, name.upper())
        except No as exc:
            fault = (
                "<SOAP-ENV:Fault><faultcode>SOAP-ENV:Client</faultcode><faultstring>RFC Error"
                f"</faultstring><detail><message>{exc}</message></detail></SOAP-ENV:Fault>"
            )
            return 500, [], self._envelope(fault)
        out = f'<r:{function}.Response xmlns:r="urn:x">{inside}</r:{function}.Response>'
        return 200, [("Content-Type", "text/xml")], self._envelope(out)

    @staticmethod
    def _envelope(inside: str) -> bytes:
        return (
            '<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/">'
            f"<SOAP-ENV:Body>{inside}</SOAP-ENV:Body></SOAP-ENV:Envelope>"
        ).encode()

    @staticmethod
    def _return(kind: str, text: str) -> str:
        return f"<RETURN><item><TYPE>{kind}</TYPE><MESSAGE>{text}</MESSAGE></item></RETURN>"

    def RFC_PING(self, call, who) -> str:
        return ""

    def SUSR_USER_CHANGE_PASSWORD_RFC(self, call, who) -> str:
        name = call.findtext("BNAME")
        user = self.users.get(name)
        if self.refuse_own:
            raise No(self.refuse_own)
        if user is None or user[0] != call.findtext("PASSWORD") or user[1] in "BS":
            raise No("CHANGE_NOT_ALLOWED")
        if name in self.already_changed and not user[2]:
            raise No("CHANGE_NOT_ALLOWED")
        self.already_changed.add(name)
        self.users[name] = [call.findtext("NEW_PASSWORD"), user[1], False]
        return ""

    def BAPI_USER_GET_DETAIL(self, call, who) -> str:
        user = self.users.get(call.findtext("USERNAME"))
        if user is None:
            return self._return("E", "User does not exist")
        return f"<LOGONDATA><USTYP>{user[1]}</USTYP></LOGONDATA>{self._return('S', 'fine')}"

    def BAPI_USER_CHANGE(self, call, who) -> str:
        if who != "SAPADM":
            return self._return("E", "You are not authorized to change users")
        assert call.findtext("PASSWORDX/BAPIPWD") == "X"
        user = self.users[call.findtext("USERNAME")]
        user[0], user[2] = call.findtext("PASSWORD/BAPIPWD"), user[1] not in "BS"
        return self._return("S", "User has changed")


@pytest.fixture(scope="module")
def cert():
    return make_cert("sap")


@pytest.fixture
def host(cert):
    fake = FakeSap(cert)
    yield fake
    fake.stop()


@pytest.fixture
def lab(client, admin):
    settings = get_settings()
    settings.rotation_enabled = True
    yield TlsLab(client, admin)
    settings.rotation_enabled = False


def _ctx() -> DriverContext:
    return DriverContext(Transcript([]), connect_timeout=5, command_timeout=5)


def _target(port: int, cert, client: str | None = "100") -> TargetRef:
    return TargetRef(
        "t", "s4", "127.0.0.1", port, "sap", "https", None, database=client,
        pinned_tls_pem=cert and cert.cert_pem, pinned_tls_fingerprint=cert and cert.fingerprint,
    )  # fmt: skip


async def _change(host, cert, name: str, by: Credential, current: str | None):
    ctx = _ctx()
    session = await driver.connect(_target(host.port, cert), by, ctx)
    try:
        result = await driver.change(session, AccountRef("a", name), current, NEW, ctx)
    finally:
        await session.close()
    kept = f"{result.detail}{result.transcript}"
    assert not [s for s in (NEW, START, ADMIN) if s in kept], kept
    return result


async def test_signing_in(host, cert):
    async def verify(password: str, pin=cert, client="100"):
        target = _target(host.port, pin, client)
        return await driver.verify(target, AccountRef("a", "buyer"), password, _ctx())

    assert (await verify(START)).ok
    assert (await verify("Wrong-1-Passw0rd")).outcome == Outcome.AUTH_FAILED
    host.page = True
    assert (await verify("Wrong-1-Passw0rd")).outcome == Outcome.AUTH_FAILED
    host.asked.clear()
    assert (await verify(START, make_cert("other"))).outcome == Outcome.HOST_KEY_MISMATCH
    assert (await verify(START, None)).outcome == Outcome.REFUSED
    assert "client" in (await verify(START, client=None)).detail
    assert host.asked == []
    host.active = False
    off = await verify(START)
    assert off.outcome == Outcome.REJECTED_BY_DEVICE and "SICF" in off.detail


async def test_a_user_changes_itself_once_a_day(host, cert):
    own = Credential("BUYER", START)
    assert (await _change(host, cert, "BUYER", own, START)).ok
    assert host.users["BUYER"] == [NEW, "A", False]
    again = await _change(host, cert, "BUYER", Credential("BUYER", NEW), NEW)
    assert again.outcome == Outcome.REJECTED_BY_DEVICE and "one a day" in again.detail
    service = await _change(host, cert, "RFCUSER", Credential("RFCUSER", START), START)
    assert service.outcome == Outcome.REJECTED_BY_DEVICE and "reconcile" in service.detail


async def test_an_administrator_resets(host, cert):
    admin = Credential("SAPADM", ADMIN)
    assert (await _change(host, cert, "BUYER", admin, None)).ok
    assert host.users["BUYER"] == [NEW, "A", False], "and it is not initial"
    host.asked.clear()
    assert (await _change(host, cert, "RFCUSER", admin, None)).ok
    assert host.users["RFCUSER"][0] == NEW
    assert "SUSR_USER_CHANGE_PASSWORD_RFC" not in host.asked
    missing = await _change(host, cert, "NOBODY", admin, None)
    assert "does not exist" in missing.detail and "Nothing was changed" in missing.detail
    refused = await _change(host, cert, "SAPADM", Credential("BUYER", NEW), None)
    assert refused.outcome == Outcome.REJECTED_BY_DEVICE and "authorized" in refused.detail


async def test_half_a_reset_is_said_to_be_unclear(host, cert):
    admin = Credential("SAPADM", ADMIN)
    host.refuse_own = "PASSWORD_NOT_ALLOWED"
    half = await _change(host, cert, "BUYER", admin, None)
    assert half.outcome == Outcome.AMBIGUOUS and "Reconcile again" in half.detail
    assert host.users["BUYER"][0] not in half.transcript
    host.refuse_own = None
    assert (await _change(host, cert, "BUYER", admin, None)).ok
    host.hang_up_at = "BAPI_USER_CHANGE"
    assert (await _change(host, cert, "BUYER", admin, None)).outcome == Outcome.AMBIGUOUS


async def test_rotation_from_the_console(lab, host, cert):
    box = await lab.box("sap", "https", host.port, pin=cert.fingerprint)
    resp = await lab.client.patch(
        f"/targets/{box['id']}", headers=lab.admin, json={"database": "100"}
    )
    assert resp.status_code == 200 and resp.json()["data"]["database"] == "100", resp.text
    account = await lab.login(box, "BUYER")
    assert (await lab.go(account))["status"] == "succeeded"
    assert host.users["BUYER"][0] == await lab.current(account["id"]) != START
    host.users["BUYER"][0] = "Changed-Elsewhere-5"  # gitleaks:allow
    lab.secrets.add(ADMIN)
    await lab.helped_by(account, "SAPADM", ADMIN)
    assert (await lab.go(account, "reconcile"))["status"] == "succeeded"
    assert host.users["BUYER"][0] == await lab.current(account["id"])
