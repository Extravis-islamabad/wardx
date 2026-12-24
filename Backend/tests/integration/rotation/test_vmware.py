"""The VMware ESXi driver, against a small stand-in that speaks its web services over real TLS.
A real host has not been tried."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from xml.etree import ElementTree
from xml.sax.saxutils import escape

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
from src.rotation.drivers.vmware_esxi import VmwareEsxiDriver
from tests.integration.rotation.rotation_support import START
from tests.integration.rotation.tls_lab import TlsLab
from tests.tls_support import make_cert, server_context

pytestmark = pytest.mark.asyncio(loop_scope="session")

NEW = "Next-Passw0rd-2y"  # gitleaks:allow
ROOT = "Root-Passw0rd-9z<&>"  # gitleaks:allow
driver = VmwareEsxiDriver()


class FakeEsxi:
    """Users with a password and a description; sessions by cookie."""

    def __init__(self, cert) -> None:
        self.users = {
            "root": [ROOT, "Administrator"],
            "backup": [START, "Backup <software>"],
            "norole": [START, ""],
            "vpxuser": ["made up", ""],
        }
        self.sessions: dict[str, str] = {}
        self.asked: list[str] = []
        self.vcenter = self.hang_up = False
        host = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers["Content-Length"]))
                assert self.path == "/sdk" and "urn:vim25/" in self.headers["SOAPAction"]
                call = ElementTree.fromstring(body)[0][0]  # noqa: S314 - from the driver under test
                for node in call.iter():
                    node.tag = node.tag.partition("}")[2]
                host.asked.append(call.tag)
                cookie = (self.headers.get("Cookie") or "").partition("=")[2]
                try:
                    status, said = 200, getattr(host, call.tag)(call, host.sessions.get(cookie))
                except LookupError as exc:
                    status, said = 500, host._fault(str(exc.args[0]))
                if host.hang_up and call.tag in ("ChangePassword", "UpdateUser"):
                    self.connection.close()
                    return
                out = (
                    '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
                    'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><soapenv:Body>'
                    f"{said}</soapenv:Body></soapenv:Envelope>"
                ).encode()
                self.send_response(status)
                if call.tag == "Login" and status == 200:
                    name = call.findtext("userName")
                    host.sessions[f"s-{name}"] = name
                    self.send_header("Set-Cookie", f"vmware_soap_session=s-{name}; Path=/")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *args) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.handle_error = lambda *args: None
        self.server.socket = server_context(cert).wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @staticmethod
    def _fault(kind: str) -> str:
        return (
            "<soapenv:Fault><faultcode>ServerFaultCode</faultcode><faultstring>No.</faultstring>"
            f'<detail><{kind}Fault xmlns="urn:vim25" xsi:type="{kind}"/></detail></soapenv:Fault>'
        )

    def RetrieveServiceContent(self, call, who) -> str:
        own = '<accountManager type="HostLocalAccountManager">ha-localacctmgr</accountManager>'
        return (
            '<RetrieveServiceContentResponse xmlns="urn:vim25"><returnval>'
            '<sessionManager type="SessionManager">ha-sessionmgr</sessionManager>'
            '<userDirectory type="UserDirectory">ha-user-directory</userDirectory>'
            f"{'' if self.vcenter else own}</returnval></RetrieveServiceContentResponse>"
        )

    def Login(self, call, who) -> str:
        name = call.findtext("userName")
        if self.users.get(name, [None])[0] != call.findtext("password"):
            raise LookupError("InvalidLogin")
        if name == "norole":
            raise LookupError("NoPermission")
        return '<LoginResponse xmlns="urn:vim25"/>'

    def Logout(self, call, who) -> str:
        self.sessions = {k: v for k, v in self.sessions.items() if v != who}
        return "<LogoutResponse/>"

    def ChangePassword(self, call, who) -> str:
        user = self.users[call.findtext("user")]
        if user[0] != call.findtext("oldPassword"):
            raise LookupError("InvalidLogin")
        user[0] = call.findtext("newPassword")
        return "<ChangePasswordResponse/>"

    def UpdateUser(self, call, who) -> str:
        if who != "root":
            raise LookupError("NoPermission")
        spec = call.find("user")
        assert call.findtext("_this") == "ha-localacctmgr"
        self.users[spec.findtext("id")] = [spec.findtext("password"), spec.findtext("description")]
        return "<UpdateUserResponse/>"

    def RetrieveUserGroups(self, call, who) -> str:
        if who != "root":
            raise LookupError("NoPermission")
        wanted = call.findtext("searchStr") or ""
        rows = "".join(
            f"<returnval><principal>{n}</principal><fullName>{escape(d)}</fullName>"
            "<group>false</group></returnval>"
            for n, (_, d) in self.users.items()
            if not wanted or n == wanted
        )
        return f'<RetrieveUserGroupsResponse xmlns="urn:vim25">{rows}</RetrieveUserGroupsResponse>'


@pytest.fixture(scope="module")
def cert():
    return make_cert("esxi")


@pytest.fixture
def host(cert):
    fake = FakeEsxi(cert)
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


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
        "t", "esx1", "127.0.0.1", port, "vmware_esxi", "https", None,
        pinned_tls_pem=cert and cert.cert_pem, pinned_tls_fingerprint=cert and cert.fingerprint,
    )  # fmt: skip


async def _change(host, cert, name: str, by: Credential, current: str | None):
    ctx = _ctx()
    session = await driver.connect(_target(host.port, cert), by, ctx)
    try:
        result = await driver.change(session, AccountRef("a", name), current, NEW, ctx)
    finally:
        await session.close()
    assert not [s for s in (NEW, START, ROOT) if s in f"{result.detail}{result.transcript}"]
    return result


async def test_signing_in(host, cert):
    async def verify(name: str, password: str, pin=cert):
        return await driver.verify(_target(host.port, pin), AccountRef("a", name), password, _ctx())

    assert (await verify("root", ROOT)).ok
    assert host.sessions == {}, "every session is ended"
    assert (await verify("root", "Wrong-1-Passw0rd")).outcome == Outcome.AUTH_FAILED
    refused = await verify("norole", START)
    assert refused.outcome == Outcome.REJECTED_BY_DEVICE and "lockdown" in refused.detail
    host.asked.clear()
    wrong = await verify("root", ROOT, make_cert("other"))
    assert wrong.outcome == Outcome.HOST_KEY_MISMATCH, wrong
    assert wrong.presented_fingerprint == cert.fingerprint
    assert (await verify("root", ROOT, None)).outcome == Outcome.REFUSED
    assert host.asked == []
    host.vcenter = True
    assert "vCenter" in (await verify("root", ROOT)).detail
    assert "Login" not in host.asked


async def test_changing(host, cert):
    own, root = Credential("backup", START), Credential("root", ROOT)
    refused = await _change(host, cert, "root", own, None)
    assert refused.outcome == Outcome.REJECTED_BY_DEVICE
    assert (await _change(host, cert, "backup", own, START)).ok
    assert host.users["backup"] == [NEW, "Backup <software>"]
    host.users["backup"][0] = "Someone-Else-5"
    assert (await _change(host, cert, "backup", root, None)).ok
    assert host.users["backup"] == [NEW, "Backup <software>"]
    missing = await _change(host, cert, "nobody", root, None)
    assert "no local user nobody" in missing.detail and "nobody" not in host.users
    host.hang_up = True
    assert (await _change(host, cert, "backup", root, None)).outcome == Outcome.AMBIGUOUS


async def test_listing(host, cert):
    ctx = _ctx()
    session = await driver.connect(_target(host.port, cert), Credential("root", ROOT), ctx)
    found = await driver.list_accounts(session, ctx)
    assert [(f.username, f.privileged) for f in found] == [
        ("backup", False), ("norole", False), ("root", True),
    ]  # fmt: skip
    session = await driver.connect(_target(host.port, cert), Credential("backup", START), ctx)
    with pytest.raises(DriverError, match="may not list"):
        await driver.list_accounts(session, ctx)


async def test_rotation_from_the_console(lab, host, cert):
    box = await lab.box("vmware_esxi", "https", host.port, pin=cert.fingerprint)
    account = await lab.login(box, "backup")
    assert (await lab.go(account))["status"] == "succeeded"
    assert host.users["backup"][0] == await lab.current(account["id"]) != START
    host.users["backup"][0] = "Changed-Elsewhere-5"  # gitleaks:allow
    lab.secrets.add(ROOT)
    await lab.helped_by(account, "root", ROOT)
    assert (await lab.go(account, "reconcile"))["status"] == "succeeded"
    assert host.users["backup"][0] == await lab.current(account["id"])
