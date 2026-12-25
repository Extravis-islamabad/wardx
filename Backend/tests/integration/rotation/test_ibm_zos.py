"""The IBM z/OS driver, against a stand-in for z/OSMF written from IBM's documentation. A real
z/OS has not been tried."""

from __future__ import annotations

import json
import re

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
from src.rotation.drivers.ibm_zos import IbmZosDriver
from tests.integration.rotation.fake_web import FakeWeb, HangUp
from tests.integration.rotation.rotation_support import START
from tests.integration.rotation.tls_lab import TlsLab
from tests.tls_support import make_cert

pytestmark = pytest.mark.asyncio(loop_scope="session")

NEW = "Next-Phrase-2y'quoted"  # gitleaks:allow
ADMIN = "Admin-Phrase-9z"  # gitleaks:allow
driver = IbmZosDriver()


class FakeZosmf(FakeWeb):
    def __init__(self, cert) -> None:
        super().__init__(cert)
        self.users = {"IBMUSER": ADMIN, "BATCH01": START, "OTHER": START}
        self.expired: set[str] = set()
        self.revoked: set[str] = set()
        self.tokens: dict[str, str] = {}
        self.asked: list[str] = []
        self.said: list[str] = []  # what TSO prints for ALTUSER instead of doing it
        self.hang_up = self.old = False

    def answer(self, method, path, headers, body):
        assert headers.get("X-CSRF-ZOSMF-HEADER") is not None
        self.asked.append(f"{method} {path}")
        if self.old:
            return 404, [], b"<html>not here</html>"
        if path == "/zosmf/services/authenticate":
            return getattr(self, f"_{method.lower()}")(headers, body)
        assert (method, path) == ("PUT", "/zosmf/tsoApp/v1/tso")
        who = self.tokens[headers["Cookie"].partition("=")[2]]
        return self._tso(who, json.loads(body)["tsoCmd"])

    @staticmethod
    def _codes(status, code, reason, headers=()):
        said = {"returnCode": code, "reasonCode": reason, "message": "As documented."}
        return status, list(headers), json.dumps(said).encode()

    def _post(self, headers, body):
        name, password = self.basic(headers)
        name = name.upper()
        if self.users.get(name) != password:
            return self._codes(401, 8, 1)
        if name in self.revoked:
            return self._codes(401, 8, 28)
        if name in self.expired:
            return self._codes(401, 8, 12)
        self.tokens[f"t-{name}"] = name
        return self._codes(200, 0, 0, [("Set-Cookie", f"jwtToken=t-{name}; Secure; HttpOnly")])

    def _delete(self, headers, body):
        del self.tokens[headers["Cookie"].partition("=")[2]]
        return 204, [], b""

    def _put(self, headers, body):
        if self.hang_up:
            raise HangUp
        asked = json.loads(body)
        name = asked["userID"].upper()
        if self.users.get(name) != asked["oldPwd"]:
            return self._codes(500, 8, 2)
        if self.said:
            return self._codes(500, 8, 16)
        self.users[name] = asked["newPwd"]
        return self._codes(200, 0, 0)

    def _tso(self, who, command):
        done = re.fullmatch(r"ALTUSER (\S+) PHRASE\('((?:[^']|'')+)'\) NOEXPIRED RESUME", command)
        assert done, command
        lines = list(self.said)
        if who != "IBMUSER":
            lines = ["ICH21010I NOT AUTHORIZED TO ISSUE ALTUSER"]
        elif done[1] not in self.users:
            lines = [f"ICH21009I UNABLE TO LOCATE {done[1]}"]
        elif not lines:
            self.users[done[1]] = done[2].replace("''", "'")
            lines = ["ICH21019I 'RESUME' IGNORED. USER IS NOT CURRENTLY REVOKED."]
        rows = [{"message": line} for line in (*lines, "READY ")]
        return 200, [], json.dumps({"cmdResponse": rows, "tsoPromptReceived": "Y"}).encode()


@pytest.fixture(scope="module")
def cert():
    return make_cert("zos")


@pytest.fixture
def host(cert):
    fake = FakeZosmf(cert)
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
        "t", "lpar1", "127.0.0.1", port, "ibm_zos", "https", None,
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
    assert not [s for s in (NEW, NEW.replace("'", "''"), START, ADMIN) if s in kept], kept
    return result


async def test_signing_in(host, cert):
    async def verify(name: str, password: str, pin=cert):
        return await driver.verify(_target(host.port, pin), AccountRef("a", name), password, _ctx())

    assert (await verify("batch01", START)).ok
    assert host.tokens == {}, "every session is ended"
    assert (await verify("BATCH01", "Wrong-1-Phrase")).outcome == Outcome.AUTH_FAILED
    host.expired.add("BATCH01")
    late = await verify("BATCH01", START)
    assert late.outcome == Outcome.REJECTED_BY_DEVICE and "expired" in late.detail
    host.revoked.add("OTHER")
    assert "revoked" in (await verify("OTHER", START)).detail
    host.asked.clear()
    assert (await verify("OTHER", START, make_cert("other"))).outcome == Outcome.HOST_KEY_MISMATCH
    assert (await verify("OTHER", START, None)).outcome == Outcome.REFUSED
    assert host.asked == []
    host.old = True
    assert "PH34912" in (await verify("OTHER", START)).detail


async def test_changing(host, cert):
    own, admin = Credential("BATCH01", START), Credential("IBMUSER", ADMIN)
    refused = await _change(host, cert, "OTHER", own, None)
    assert refused.outcome == Outcome.REJECTED_BY_DEVICE and "ICH21010I" in refused.detail
    assert (await _change(host, cert, "BATCH01", own, START)).ok
    assert host.users["BATCH01"] == NEW
    host.users["BATCH01"] = "Someone-Else-5"
    assert (await _change(host, cert, "batch01", admin, None)).ok
    assert host.users["BATCH01"] == NEW
    assert "ICH21009I" in (await _change(host, cert, "NOBODY", admin, None)).detail
    odd = await _change(host, cert, "X') SPECIAL", admin, None)
    assert odd.outcome == Outcome.REFUSED


async def test_what_racf_refuses(host, cert):
    own, admin = Credential("BATCH01", START), Credential("IBMUSER", ADMIN)
    host.said = ["ICH21039I PASSWORD PHRASE REJECTED BY RACF RULES."]
    assert (await _change(host, cert, "OTHER", admin, None)).outcome == Outcome.REJECTED_BY_DEVICE
    assert "rules" in (await _change(host, cert, "BATCH01", own, START)).detail
    # The phrase is new, but expired: nobody can say it is as it was.
    host.said = ["ICH21005I NOT AUTHORIZED TO SPECIFY NOEXPIRED, OPERAND IGNORED."]
    assert (await _change(host, cert, "OTHER", admin, None)).outcome == Outcome.AMBIGUOUS
    host.hang_up = True
    assert (await _change(host, cert, "BATCH01", own, START)).outcome == Outcome.AMBIGUOUS


async def test_rotation_from_the_console(lab, host, cert):
    box = await lab.box("ibm_zos", "https", host.port, pin=cert.fingerprint)
    account = await lab.login(box, "BATCH01")
    assert (await lab.go(account))["status"] == "succeeded"
    assert host.users["BATCH01"] == await lab.current(account["id"]) != START
    host.users["BATCH01"] = "Changed-Elsewhere-5"  # gitleaks:allow
    lab.secrets.add(ADMIN)
    await lab.helped_by(account, "IBMUSER", ADMIN)
    assert (await lab.go(account, "reconcile"))["status"] == "succeeded"
    assert host.users["BATCH01"] == await lab.current(account["id"])
