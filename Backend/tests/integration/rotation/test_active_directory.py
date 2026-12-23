"""The Active Directory driver: end to end against a small fake domain controller, and
(in GitHub's tests) against a real one, Samba."""

from __future__ import annotations

import os

import pytest

from src.core.config import get_settings
from src.rotation.drivers.active_directory import ActiveDirectoryDriver
from src.rotation.drivers.base import (
    AccountRef,
    Credential,
    DriverContext,
    Outcome,
    TargetRef,
    Transcript,
)
from tests.integration.rotation.fake_ad import FakeAd
from tests.integration.rotation.rotation_support import START, one
from tests.integration.rotation.tls_lab import TlsLab
from tests.tls_support import make_cert

pytestmark = pytest.mark.asyncio(loop_scope="session")

ADMIN = "Ad-Admin-Passw0rd-2y"  # gitleaks:allow
USER, HELPER = "svc-backup", "pamx-reset"


class AdLab(TlsLab):
    async def boot(self, **setup) -> dict:
        self.secrets.add(ADMIN)
        self.dc = FakeAd(make_cert("dc-01"), {USER: START, HELPER: ADMIN}, **setup).start()
        self.dc.admins.add(HELPER)
        return await self.box(
            "active_directory", "ldaps", self.dc.port, pin=self.dc.cert.fingerprint
        )


@pytest.fixture
async def ad(client, admin):
    settings = get_settings()
    settings.rotation_enabled = True
    env = AdLab(client, admin)
    yield env
    settings.rotation_enabled = False
    env.dc.stop()


@pytest.mark.parametrize(
    ("username", "signs_in_as"),
    [
        (USER, f"{USER}@corp.example"),
        (f"CORP\\{USER}", f"CORP\\{USER}"),
        (f"{USER}@corp.example", f"{USER}@corp.example"),
    ],
)
async def test_an_account_changes_its_own_password(ad, username, signs_in_as):
    account = await ad.login(await ad.boot(), username)
    job = await ad.go(account)
    assert (job["status"], job["verify_result"]) == ("succeeded", "verified"), job
    assert ad.dc.users[USER] == await ad.current(account["id"]) != START
    assert set(ad.dc.logins) == {signs_in_as}


async def test_a_lost_password_is_reset_by_another_account(ad):
    account = await ad.login(await ad.boot(), USER, "Not-The-Real-One-9")  # gitleaks:allow
    await ad.helped_by(account, HELPER, ADMIN)
    job = await ad.go(account, "reconcile")
    assert (job["status"], job["verify_result"]) == ("succeeded", "verified"), job
    assert ad.dc.users[USER] == await ad.current(account["id"])


async def test_an_account_without_the_right_cannot_reset(ad):
    account = await ad.login(await ad.boot(), USER)
    ad.dc.admins.clear()
    await ad.helped_by(account, HELPER, ADMIN)
    job = await ad.go(account, "reconcile")
    assert job["status"] == "failed" and "may not set the password" in job["detail"], job
    assert ad.dc.users[USER] == START


@pytest.mark.parametrize(
    ("username", "state", "why"),
    [("nobody-here", None, "no single account"), (USER, "533", "is disabled")],
)
async def test_a_missing_or_disabled_account_is_left_alone(ad, username, state, why):
    account = await ad.login(await ad.boot(), username)
    if state:
        ad.dc.states[username] = state
    await ad.helped_by(account, HELPER, ADMIN)
    job = await ad.go(account, "reconcile")
    assert job["status"] == "failed" and why in job["detail"], job
    assert ad.dc.users[USER] == START


async def test_the_domain_policy_can_refuse(ad):
    account = await ad.login(await ad.boot(), USER)
    ad.dc.refuse_policy = True
    job = await ad.go(account)
    assert job["status"] == "failed" and "password policy" in job["detail"], job
    assert ad.dc.users[USER] == START == await ad.current(account["id"])


@pytest.mark.parametrize(("state", "why"), [("775", "locked out"), ("773", "must change")])
async def test_verify_says_why_a_login_fails(ad, state, why):
    account = await ad.login(await ad.boot(), USER)
    ad.dc.states[USER] = state
    job = await ad.go(account, "verify")
    assert why in f"{job['detail']}{job['steps']}", job
    assert job["verify_result"] != "verified"


async def test_a_read_only_controller_is_refused(ad):
    account = await ad.login(await ad.boot(read_only=True), USER)
    job = await ad.go(account, "verify")
    assert "read-only domain controller" in f"{job['detail']}{job['steps']}", job
    assert not ad.dc.logins


async def test_another_certificate_gets_no_login(ad):
    box = await ad.boot()
    account = await ad.login(box, USER)
    ad.dc.cert = make_cert("someone else")
    job = await ad.go(account, "verify")
    assert "CERTIFICATE MISMATCH" in f"{job['detail']}{job['steps']}", job
    assert not ad.dc.logins
    row = await one(
        "SELECT tls_cert_mismatch_fingerprint f FROM inventory.targets WHERE id = :i", i=box["id"]
    )
    assert row["f"] == ad.dc.cert.fingerprint


# ── A real domain controller (Samba), started by GitHub's tests ──

REAL = os.environ.get("WARDX_TEST_AD", "")  # host:port, with svc-own and svc-lost in it
REAL_ADMIN = os.environ.get("WARDX_TEST_AD_ADMIN", "")


@pytest.mark.skipif(not REAL, reason="no domain controller (WARDX_TEST_AD)")
async def test_against_a_real_domain_controller():
    host, port = REAL.split(":")
    driver = ActiveDirectoryDriver()
    pem, shown = await driver.fetch_certificate(host, int(port), 10)
    target = TargetRef(
        "t", "dc", host, int(port), "active_directory", "ldaps", None, pinned_tls_pem=pem,
        pinned_tls_fingerprint=shown,
    )  # fmt: skip
    first, second = "Real-Passw0rd-11aa", "Real-Passw0rd-22bb"  # gitleaks:allow

    def ctx() -> DriverContext:
        return DriverContext(Transcript([]), connect_timeout=10, command_timeout=10)

    async def works(name: str, password: str) -> bool:
        result = await driver.verify(target, AccountRef("a", name), password, ctx())
        assert result.outcome in (Outcome.OK, Outcome.AUTH_FAILED), result
        return result.ok

    async def change(by: Credential, name: str, current: str | None, new: str):
        session = await driver.connect(target, by, ctx())
        try:
            return await driver.change(session, AccountRef("a", name), current, new, ctx())
        finally:
            await session.close()

    admin = Credential("Administrator", REAL_ADMIN)
    assert (await change(admin, "svc-own", None, first)).ok
    assert await works("svc-own", first)
    # Not the old password: a domain goes on accepting that one for an hour.
    assert not await works("svc-own", "Never-Set-Passw0rd-1")
    own = Credential("svc-own", first)
    assert (await change(own, "svc-own", first, second)).ok
    assert await works("svc-own", second)

    own = Credential("svc-own", second)
    refused = await change(own, "svc-lost", None, first)
    assert refused.outcome == Outcome.REJECTED_BY_DEVICE and "may not set" in refused.detail
    short = await change(admin, "svc-lost", None, "short")
    assert short.outcome == Outcome.REJECTED_BY_DEVICE and "policy" in short.detail, short
    missing = await change(admin, "nobody-here", None, first)
    assert "no single account" in missing.detail

    session = await driver.connect(target, admin, ctx())
    try:
        found = {a.username: a.privileged for a in await driver.list_accounts(session, ctx())}
        systems = await driver.list_systems(session, ctx())
    finally:
        await session.close()
    assert found["Administrator"] and found["svc-own"] is False and "krbtgt" not in found
    assert systems, "the controller itself is a computer of the domain"
