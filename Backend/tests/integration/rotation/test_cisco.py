"""The Cisco IOS driver end to end: real SSH and the whole rotation engine, against a
simulated router (no lab device yet, so the driver is lab-unverified)."""

from __future__ import annotations

import pytest

from src.core.config import get_settings
from src.rotation.drivers.registry import default_registry
from tests.integration.rotation.fake_cisco import FakeCisco
from tests.integration.rotation.rotation_support import Lab, sql, tag

pytestmark = pytest.mark.asyncio(loop_scope="session")

START = "Start-Passw0rd-1x"  # gitleaks:allow
ADMIN = "Admin-Passw0rd-2y"  # gitleaks:allow
ENABLE = "Enable-Passw0rd-3z"  # gitleaks:allow
USER = "netadmin"


class CiscoLab(Lab):
    def __init__(self, client, admin) -> None:
        super().__init__(client, admin)
        self.registry = default_registry()

    async def boot(self, **kwargs) -> FakeCisco:
        users = kwargs.pop("users", {USER: START, "pamxadmin": ADMIN})
        self.router = await FakeCisco(users, **kwargs).start()
        resp = await self.client.post(
            "/targets",
            headers=self.admin,
            json={
                "name": f"cisco-{tag()}",
                "address": "127.0.0.1",
                "port": self.router.port,
                "platform": "cisco_ios",
                "protocol": "ssh",
                "rotation_allowed": True,
            },
        )
        assert resp.status_code == 201, resp.text
        self.box = resp.json()["data"]
        await sql(
            "UPDATE inventory.targets SET ssh_host_key = :k WHERE id = :i",
            k=self.router.key.export_public_key("openssh").decode().strip(),
            i=self.box["id"],
        )
        return self.router

    async def login(self, username: str = USER, password: str = START) -> dict:
        return await self.account(
            password=password, target=self.box, username=username, on_device=False
        )

    async def rotate(self, account: dict, op: str = "rotate") -> dict:
        job = await self.run((await self.request(account["id"], op))["id"])
        # Neither a password nor a hash is ever kept in what the job recorded.
        kept = "".join(f"{s['detail']}{s['transcript']}" for s in job["steps"])
        router = self.router
        secrets = {START, ADMIN, ENABLE, *router.users.values(), *router.saved.values()}
        assert not [s for s in secrets if s in kept]
        assert "$9$" not in kept and "0822455D0A16" not in kept
        return job


@pytest.fixture
async def cisco(client, admin):
    settings = get_settings()
    settings.rotation_enabled = True
    env = CiscoLab(client, admin)
    yield env
    settings.rotation_enabled = False
    await env.router.stop()


def step(job: dict, name: str) -> dict:
    return next(s for s in job["steps"] if s["step"] == name)


@pytest.mark.parametrize("scrypt", [True, False])
async def test_a_password_is_changed_saved_and_verified(cisco, scrypt):
    router = await cisco.boot(scrypt=scrypt)
    account = await cisco.login()
    job = await cisco.rotate(account)
    assert (job["status"], job["verify_result"]) == ("succeeded", "verified"), job
    new = await cisco.current(account["id"])
    assert new != START and router.users[USER] == new
    router.reload()
    assert router.users[USER] == new  # it was saved, not only set
    assert router.users["pamxadmin"] == ADMIN
    sent = [x for x in router.typed if x.startswith("username ")]
    assert len(sent) == (1 if scrypt else 2)


async def test_a_low_privilege_login_uses_its_enable_password(cisco):
    router = await cisco.boot(privilege=1, enable=ENABLE)
    account = await cisco.login()
    job = await cisco.rotate(account)
    assert job["status"] == "failed" and "no enable password" in job["detail"], job
    assert router.users[USER] == START

    templates = (await cisco.client.get("/templates", headers=cisco.admin)).json()["data"]
    template = next(t for t in templates if t["name"] == "Network device login")

    async def store(value: str) -> None:
        resp = await cisco.client.put(
            f"/accounts/{account['id']}/fields",
            headers=cisco.admin,
            json={"template_id": template["id"], "fields": {"enable_password": value}},
        )
        assert resp.status_code == 200, resp.text

    await store("wrong-one")
    job = await cisco.rotate(account)
    assert job["status"] == "failed" and "refused the enable password" in job["detail"], job
    assert router.typed.count("wrong-one") == 1  # one try only
    assert router.users[USER] == START

    await store(ENABLE)
    job = await cisco.rotate(account)
    assert job["status"] == "succeeded", job
    assert router.users[USER] == await cisco.current(account["id"]) != START


async def test_a_lost_password_is_reset_through_another_administrator(cisco):
    router = await cisco.boot()
    account = await cisco.login(password="Not-The-Device-One-9")  # gitleaks:allow
    helper = await cisco.login("pamxadmin", ADMIN)
    await sql(
        "UPDATE inventory.accounts SET reconcile_account_id = :r WHERE id = :i",
        r=helper["id"],
        i=account["id"],
    )
    job = await cisco.rotate(account, "reconcile")
    assert job["status"] == "succeeded", job
    assert router.users[USER] == await cisco.current(account["id"])
    assert router.users["pamxadmin"] == ADMIN


@pytest.mark.parametrize(
    ("setup", "message"),
    [
        ({"old_style": {USER}}, "stored the old way"),
        (
            {
                "config": [
                    "aaa authentication login default group tacacs+ local",
                    "line con 0",
                    "line vty 0 4",
                ]
            },
            "AAA server",
        ),
    ],
)
async def test_a_change_that_could_not_work_is_never_sent(cisco, setup, message):
    router = await cisco.boot(**setup)
    account = await cisco.login()
    job = await cisco.rotate(account)
    assert job["status"] == "failed" and message in job["detail"], job
    assert router.users[USER] == START
    assert "configure terminal" not in router.typed


async def test_local_logins_on_the_vty_lines_are_not_mistaken_for_aaa(cisco):
    await cisco.boot(
        config=[
            "aaa authentication login default group tacacs+ local",
            "aaa authentication login SSH local",
            "line vty 0 4",
            " login authentication SSH",
        ]
    )
    job = await cisco.rotate(await cisco.login())
    assert job["status"] == "succeeded", job


async def test_a_user_the_device_does_not_have_is_not_created(cisco):
    router = await cisco.boot()
    account = await cisco.login("ghost")
    helper = await cisco.login("pamxadmin", ADMIN)
    await sql(
        "UPDATE inventory.accounts SET reconcile_account_id = :r WHERE id = :i",
        r=helper["id"],
        i=account["id"],
    )
    job = await cisco.rotate(account, "reconcile")
    assert job["status"] == "failed" and "no local user" in job["detail"], job
    assert "ghost" not in router.users


async def test_a_refused_password_leaves_the_old_one_in_use(cisco):
    router = await cisco.boot(
        faults={"username": ["% Password too short - must be at least 30 characters."]}
    )
    account = await cisco.login()
    job = await cisco.rotate(account)
    assert job["status"] == "failed" and "refused the change" in job["detail"], job
    assert await cisco.current(account["id"]) == START == router.users[USER]


@pytest.mark.parametrize("fault", ["drop", "drop-after", "% Something PAMX does not know"])
async def test_an_unclear_answer_is_settled_by_logging_in(cisco, fault):
    router = await cisco.boot(faults={"username": [fault]})
    account = await cisco.login()
    job = await cisco.rotate(account)
    assert job["status"] == "succeeded", job
    assert router.users[USER] == await cisco.current(account["id"]) != START


async def test_a_configuration_lock_is_waited_out(cisco):
    router = await cisco.boot(
        faults={"configure": ["% Configuration mode is locked by process 'x'"]}
    )
    account = await cisco.login()
    job = await cisco.rotate(account)
    assert job["status"] == "succeeded" and job["attempts"] == 2, job
    assert (USER, False) not in router.logins[:-1]  # only the final wrong-password check
    assert router.users[USER] == await cisco.current(account["id"])


async def test_when_saving_fails_the_old_password_is_put_back(cisco):
    busy = "startup-config file open failed (Device or resource busy)"
    router = await cisco.boot(faults={"copy": [busy, busy]})
    account = await cisco.login()
    job = await cisco.rotate(account)
    assert job["status"] == "failed" and "rolled back" in job["detail"], job
    assert router.users[USER] == START == await cisco.current(account["id"])


async def test_verify_logs_in_and_changes_nothing(cisco):
    router = await cisco.boot()
    account = await cisco.login()
    job = await cisco.rotate(account, "verify")
    assert (job["status"], job["verify_result"]) == ("succeeded", "verified"), job
    assert router.logins == [(USER, True), (USER, False)]
    assert router.typed == []
