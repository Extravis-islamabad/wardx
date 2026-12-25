"""The VMware vCenter driver, against a stand-in for Single Sign-On's token and administration
services. A real vCenter has not been tried."""

from __future__ import annotations

from xml.etree import ElementTree

import pytest

from src.core.config import get_settings
from src.rotation.drivers.base import (
    AccountRef,
    Credential,
    DriverContext,
    DriverError,
    Outcome,
    TargetRef,
    Transcript,
)
from src.rotation.drivers.vmware_vcenter import VmwareVcenterDriver
from tests.integration.rotation.fake_web import FakeWeb, HangUp
from tests.integration.rotation.rotation_support import START
from tests.integration.rotation.tls_lab import TlsLab
from tests.tls_support import make_cert

pytestmark = pytest.mark.asyncio(loop_scope="session")

NEW = "Next-Passw0rd-2y<&>"  # gitleaks:allow
ROOT = "Root-Passw0rd-9z<&>"  # gitleaks:allow
ADMIN = "administrator@vsphere.local"
driver = VmwareVcenterDriver()
XSI = 'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"'


class No(Exception):
    pass


class FakeSso(FakeWeb):
    def __init__(self, cert) -> None:
        super().__init__(cert)
        self.users = {"administrator": ROOT, "backup": START, "monitor": START}
        self.sessions: dict[str, str] = {}
        self.locked: set[str] = set()
        self.asked: list[str] = []
        self.hang_up = self.strict = False

    def answer(self, method, path, headers, body):
        root = ElementTree.fromstring(body)  # noqa: S314 - from the driver under test
        for node in root.iter():
            node.tag = node.tag.rpartition("}")[2]
        header, call = root.find("Header"), root.find("Body")[0]
        cookies = []
        try:
            if path == "/sts/STSService/vsphere.local":
                assert headers["SOAPAction"].endswith('/RST/Issue"')
                inside = self._issue(header, call)
            else:
                assert path == "/sso-adminserver/sdk/vsphere.local"
                assert headers["SOAPAction"] == '"urn:sso/version2"'
                self.asked.append(call.tag)
                if call.tag == "Login":
                    # The signed token comes back as it was given, line breaks and all.
                    name = header.findtext("Security/Assertion/Subject").strip()
                    assert f"<s:Subject  >\n{name}</s:Subject>".encode() in body
                    self.sessions[f"s-{name}"] = name
                    cookies = [("Set-Cookie", f"vmware_soap_session=s-{name}; Path=/; Secure")]
                    inside = ""
                else:
                    who = self.sessions.get((headers.get("Cookie") or "").partition("=")[2])
                    inside = getattr(self, call.tag)(call, who)
            status = 200
        except No as exc:
            kind, text = exc.args
            status, inside = (
                500,
                (
                    f"<S:Fault><faultcode>x</faultcode><faultstring>{text}</faultstring>"
                    f'<detail><{kind} xmlns="urn:sso"/></detail></S:Fault>'
                ),
            )
        out = (
            f'<S:Envelope xmlns:S="http://schemas.xmlsoap.org/soap/envelope/" {XSI}>'
            f"<S:Body>{inside}</S:Body></S:Envelope>"
        )
        return status, cookies, out.encode()

    def _issue(self, header, call) -> str:
        assert call.tag == "RequestSecurityToken" and call.findtext("KeyType").endswith("/Bearer")
        assert header.findtext("Security/Timestamp/Expires")
        name, _, domain = header.findtext("Security/UsernameToken/Username").partition("@")
        assert domain == "vsphere.local"
        if name in self.locked:
            raise No("x", "User account locked: {Name: x, Domain: vsphere.local}")
        if self.users.get(name) != header.findtext("Security/UsernameToken/Password"):
            raise No("x", "Invalid credentials")
        return (
            '<ns:RequestSecurityTokenResponseCollection xmlns:ns="urn:t">'
            "<ns:RequestSecurityTokenResponse><ns:RequestedSecurityToken>"
            '<s:Assertion xmlns:s="urn:saml" ID="_1"><s:Subject  >\n'
            f"{name}</s:Subject></s:Assertion>"
            "</ns:RequestedSecurityToken></ns:RequestSecurityTokenResponse>"
            "</ns:RequestSecurityTokenResponseCollection>"
        )

    def SsoAdminServiceInstance(self, call, who) -> str:
        names = ("sessionManager", "principalManagementService", "principalDiscoveryService")
        rows = "".join(f'<{n} type="T{n}">{n}</{n}>' for n in names)
        return f'<R xmlns="urn:sso"><returnval>{rows}</returnval></R>'

    def Logout(self, call, who) -> str:
        del self.sessions[f"s-{who}"]
        return ""

    def _set(self, name: str, call) -> str:
        assert call.findtext("_this") == "principalManagementService"
        if self.hang_up:
            raise HangUp
        if self.strict:
            raise No("SsoAdminFaultPasswordPolicyViolationFault", "used before")
        self.users[name] = call.findtext("newPassword")
        return ""

    def ResetSelfLocalPersonUserPassword(self, call, who) -> str:
        return self._set(who, call)

    def ResetLocalPersonUserPassword(self, call, who) -> str:
        self._only_admin(who)
        if call.findtext("userName") not in self.users:
            raise No("SsoFaultInvalidPrincipalFault", "no such user")
        return self._set(call.findtext("userName"), call)

    def FindPersonUsers(self, call, who) -> str:
        self._only_admin(who)
        assert call.findtext("criteria/domain") == "vsphere.local"
        return '<R xmlns="urn:sso">' + "".join(
            f"<returnval><id><name>{n}</name><domain>vsphere.local</domain></id>"
            f"<details><description>{n} user</description></details></returnval>"
            for n in self.users
        ) + "</R>"  # fmt: skip

    @staticmethod
    def _only_admin(who) -> None:
        if who != "administrator":
            raise No("SsoFaultNoPermissionFault", "no")


@pytest.fixture(scope="module")
def cert():
    return make_cert("vcenter")


@pytest.fixture
def host(cert):
    fake = FakeSso(cert)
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


def _target(port: int, cert) -> TargetRef:
    return TargetRef(
        "t", "vc1", "127.0.0.1", port, "vmware_vcenter", "https", None,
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
    assert not [s for s in (NEW, START, ROOT) if s in kept], kept
    return result


async def test_signing_in(host, cert):
    async def verify(name: str, password: str, pin=cert):
        return await driver.verify(_target(host.port, pin), AccountRef("a", name), password, _ctx())

    assert (await verify("backup@vsphere.local", START)).ok
    assert (await verify("backup", START)).ok, "the usual domain, when none is written"
    assert (await verify("backup", "Wrong-1-Passw0rd")).outcome == Outcome.AUTH_FAILED
    host.locked.add("backup")
    shut = await verify("backup", START)
    assert shut.outcome == Outcome.REJECTED_BY_DEVICE and "locked" in shut.detail
    assert (await verify("monitor", START, make_cert("o"))).outcome == Outcome.HOST_KEY_MISMATCH
    assert (await verify("monitor", START, None)).outcome == Outcome.REFUSED


async def test_changing(host, cert):
    own, admin = Credential("backup", START), Credential(ADMIN, ROOT)
    refused = await _change(host, cert, "monitor", own, None)
    assert refused.outcome == Outcome.REJECTED_BY_DEVICE and "may not change" in refused.detail
    assert (await _change(host, cert, "monitor", own, START)).outcome == Outcome.REFUSED
    assert (await _change(host, cert, "backup@vsphere.local", own, START)).ok
    assert (await _change(host, cert, "monitor", admin, None)).ok
    assert host.users == {"administrator": ROOT, "backup": NEW, "monitor": NEW}
    assert host.sessions == {}, "every session is ended"
    assert "no user" in (await _change(host, cert, "nobody", admin, None)).detail
    other = await _change(host, cert, "x@corp.example.com", admin, None)
    assert other.outcome == Outcome.REFUSED
    host.strict = True
    assert "policy" in (await _change(host, cert, "monitor", admin, None)).detail
    host.hang_up = True
    assert (await _change(host, cert, "monitor", admin, None)).outcome == Outcome.AMBIGUOUS


async def test_finding_the_users(host, cert):
    session = await driver.connect(_target(host.port, cert), Credential(ADMIN, ROOT), _ctx())
    found = await driver.list_accounts(session, _ctx())
    await session.close()
    assert [(a.username, a.privileged) for a in found][:2] == [
        (ADMIN, True),
        ("backup@vsphere.local", False),
    ]
    session = await driver.connect(_target(host.port, cert), Credential("backup", START), _ctx())
    with pytest.raises(DriverError):
        await driver.list_accounts(session, _ctx())
    await session.close()


async def test_rotation_from_the_console(lab, host, cert):
    box = await lab.box("vmware_vcenter", "https", host.port, pin=cert.fingerprint)
    account = await lab.login(box, "backup@vsphere.local")
    assert (await lab.go(account))["status"] == "succeeded"
    assert host.users["backup"] == await lab.current(account["id"]) != START
    host.users["backup"] = "Changed-Elsewhere-5"  # gitleaks:allow
    lab.secrets.add(ROOT)
    await lab.helped_by(account, ADMIN, ROOT)
    assert (await lab.go(account, "reconcile"))["status"] == "succeeded"
    assert host.users["backup"] == await lab.current(account["id"])
