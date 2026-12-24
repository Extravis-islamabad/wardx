"""SSH key rotation (docs/phase1/SSH_KEY_ROTATION.md): against a real ``sh``, and on GitHub also a
real OpenSSH server with sudo (WARDX_TEST_SSHD, with the users the workflow makes)."""

from __future__ import annotations

import os

import asyncssh
import pytest

from src.core.config import get_settings
from src.rotation.drivers.registry import default_registry
from src.transport.ssh import openssh_public
from tests.integration.rotation.key_server import SH, KeyServer
from tests.integration.rotation.rotation_support import Lab, put_off_jobs, read_secret, sql
from tests.integration.safes_support import tag

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.skipif(SH is None, reason="needs a sh"),
]
SSHD = os.environ.get("WARDX_TEST_SSHD", "")


def pair(kind: str = "ssh-ed25519", **options) -> tuple[str, str]:
    key = asyncssh.generate_private_key(kind, **options)
    return key.export_private_key("openssh").decode(), openssh_public(key)


def public(private: str) -> str:
    return openssh_public(asyncssh.import_private_key(private)).rsplit(" ", 1)[0]


class KeyLab(Lab):
    def __init__(self, client, admin, port: int, host_key: str) -> None:
        super().__init__(client, admin)
        self.registry = default_registry()
        self.port, self.host_key = port, host_key

    async def linux(self, platform: str = "linux") -> dict:
        resp = await self.client.post(
            "/targets",
            headers=self.admin,
            json={
                "name": f"keys-{tag()}",
                "address": "127.0.0.1",
                "port": self.port,
                "platform": platform,
                "protocol": "ssh",
                "rotation_allowed": True,
            },
        )
        assert resp.status_code == 201, resp.text
        target = resp.json()["data"]
        await sql(
            "UPDATE inventory.targets SET ssh_host_key = :k WHERE id = :i",
            k=self.host_key,
            i=target["id"],
        )
        return target

    async def key_account(self, username: str, private: str, target: dict, **body) -> dict:
        given = {"target_id": target["id"], "username": username, "secret": private}
        resp = await self.client.post(
            "/accounts", headers=self.admin, json={**given, "secret_type": "ssh_key", **body}
        )
        assert resp.status_code == 201, resp.text
        return resp.json()["data"]

    async def reconciled_by(self, account: dict, other: dict) -> None:
        resp = await self.client.patch(
            f"/accounts/{account['id']}",
            headers=self.admin,
            json={"reconcile_account_id": other["id"]},
        )
        assert resp.status_code == 200, resp.text


@pytest.fixture
async def rotation_on():
    settings = get_settings()
    before, settings.rotation_enabled = settings.rotation_enabled, True
    yield
    settings.rotation_enabled = before
    await put_off_jobs()


@pytest.fixture
async def server(tmp_path):
    server = KeyServer(tmp_path)
    await server.start()
    yield server
    await server.stop()


@pytest.fixture
async def lab(client, admin, server, rotation_on):
    return KeyLab(client, admin, server.port, openssh_public(server.host_key))


async def test_a_new_key_takes_the_place_of_the_old_one(lab, server):
    private, old = pair()
    _, other = pair()
    restricted = f'from="127.0.0.1,10.0.0.0/8",no-pty {old}'
    server.allow("deploy", "# keys of deploy", other, restricted)
    account = await lab.key_account("deploy", private, await lab.linux())
    job = await lab.run((await lab.request(account["id"]))["id"])
    assert job["status"] == "succeeded", (job["detail"], job["steps"])

    new = await lab.current(account["id"])
    assert new != private and (await lab.state(account["id"]))["sync_status"] == "in_sync"
    first, second, third = server.lines("deploy")
    assert (first, second) == ("# keys of deploy", other)
    # The new key is restricted as the old one was.
    assert third.startswith(f'from="127.0.0.1,10.0.0.0/8",no-pty {public(new)}')
    assert old.split()[1] not in server.file("deploy").read_text()
    steps = [s["step"] for s in job["steps"][1:]]
    assert steps == ["change", "verify_new_key", "remove_old_key", "verify", "verify_negative"]
    # No private key ever went to the server or into the job.
    assert "PRIVATE" not in str(server.commands) + str(job)

    verify = await lab.run((await lab.request(account["id"], "verify"))["id"])
    assert verify["status"] == "succeeded"


@pytest.mark.parametrize(
    ("kind", "options", "becomes"),
    [
        ("ssh-rsa", {"key_size": 2048}, "ssh-rsa"),
        ("ecdsa-sha2-nistp384", {}, "ecdsa-sha2-nistp384"),
    ],
)
async def test_the_kind_of_key_stays(lab, server, kind, options, becomes):
    private, old = pair(kind, **options)
    server.allow("svc", old)
    account = await lab.key_account("svc", private, await lab.linux())
    job = await lab.run((await lab.request(account["id"]))["id"])
    assert job["status"] == "succeeded", (job["detail"], job["steps"])
    new = asyncssh.import_private_key(await lab.current(account["id"]))
    assert new.get_algorithm() == becomes
    if kind == "ssh-rsa":
        assert new.convert_to_public().pyca_key.key_size == 3072


async def test_a_key_the_server_does_not_take_is_removed_again(lab, server, monkeypatch):
    private, old = pair("ecdsa-sha2-nistp256")
    server.allow("legacy", old)
    account = await lab.key_account("legacy", private, await lab.linux())
    server.refused_kinds = {"ssh-ed25519"}
    monkeypatch.setattr(
        "src.services.rotation.rotation_keys.new_key", lambda like=None: pair("ssh-ed25519")[0]
    )
    job = await lab.run((await lab.request(account["id"]))["id"])
    assert job["status"] == "failed" and "current one stays" in job["detail"]
    assert server.lines("legacy") == [old]
    assert await lab.current(account["id"]) == private


async def test_keys_kept_elsewhere_are_left_alone(lab, server):
    private, old = pair()
    server.elsewhere["central"] = old
    server.allow("central", "# nothing here")
    account = await lab.key_account("central", private, await lab.linux())
    job = await lab.run((await lab.request(account["id"]))["id"])
    assert job["status"] == "failed" and "from elsewhere" in job["detail"]
    assert server.lines("central") == ["# nothing here"]


async def test_an_old_key_that_cannot_be_removed_needs_attention(lab, server):
    private, old = pair()
    server.allow("half", old)
    account = await lab.key_account("half", private, await lab.linux())
    request = await lab.request(account["id"])

    class Stuck:
        async def __call__(self, name: str) -> None:
            server.unwritable = name == "device_changed" or server.unwritable

    job = await lab.run(request["id"], Stuck())
    assert job["status"] == "needs_attention" and "old one could not be removed" in job["detail"]
    assert len(server.lines("half")) == 2  # both work until someone decides


async def test_a_lost_key_is_replaced_through_another_account(lab, server):
    boss_key, boss = pair()
    server.allow("boss", boss)
    server.sudoers.add("boss")
    target = await lab.linux()
    boss_account = await lab.key_account("boss", boss_key, target)
    lost, _ = pair()
    account = await lab.key_account("newcomer", lost, target)
    server.home("newcomer").mkdir()
    await lab.reconciled_by(account, boss_account)
    job = await lab.run((await lab.request(account["id"], "reconcile"))["id"])
    assert job["status"] == "succeeded", (job["detail"], job["steps"])
    assert server.lines("newcomer") == [f"{public(await lab.current(account['id']))} PAMX"]
    assert any(c.startswith("sudo -n -u newcomer -H sh") for c in server.commands)

    server.sudoers.clear()
    job = await lab.run((await lab.request(account["id"], "reconcile"))["id"])
    assert job["status"] == "failed" and "through sudo" in job["detail"]


async def test_keys_rotate_on_linux_only(lab, server, client, admin):
    private, _ = pair()
    account = await lab.key_account("admin", private, await lab.linux("cisco_ios"))
    resp = await client.post(
        f"/accounts/{account['id']}/rotate", headers=admin, json={"reason": "should not"}
    )
    assert resp.status_code == 409 and "Linux and Unix only" in resp.text
    view = (await client.get(f"/accounts/{account['id']}/rotation", headers=admin)).json()["data"]
    assert "Linux and Unix only" in view["secret_refusal"] and view["effective_policy"] is None


async def test_a_key_with_a_passphrase_is_refused_with_the_reason(lab, server):
    key = asyncssh.generate_private_key("ssh-ed25519")
    locked = key.export_private_key("pkcs8-pem", passphrase="ci-only").decode()  # gitleaks:allow
    account = await lab.key_account("locked", locked, await lab.linux())
    job = await lab.run((await lab.request(account["id"]))["id"])
    assert job["status"] == "failed" and "passphrase" in job["detail"]
    assert server.logins == []


@pytest.mark.skipif(not SSHD, reason="needs a real OpenSSH server (WARDX_TEST_SSHD)")
async def test_on_a_real_openssh_server(client, admin, rotation_on):
    """pamxkey and pamxboss start with the key in WARDX_TEST_SSHD_KEY; pamxboss may use sudo."""
    host, port = SSHD.split(":")
    with open(os.environ["WARDX_TEST_SSHD_KEY"]) as fh:  # noqa: ASYNC230
        first = fh.read()
    host_key = await asyncssh.get_server_host_key(host, int(port))
    lab = KeyLab(client, admin, int(port), openssh_public(host_key))
    target = await lab.linux()
    boss = await lab.key_account("pamxboss", first, target)
    account = await lab.key_account("pamxkey", first, target)
    await lab.reconciled_by(account, boss)
    for operation in ("rotate", "rotate", "reconcile", "verify"):
        job = await lab.run((await lab.request(account["id"], operation))["id"])
        assert job["status"] == "succeeded", (operation, job)
    now = await read_secret(account["id"], (await lab.state(account["id"]))["secret_version"])
    async with asyncssh.connect(
        host,
        int(port),
        username="pamxkey",
        client_keys=[asyncssh.import_private_key(now)],
        known_hosts=None,
    ) as conn:
        done = await conn.run("cat ~/.ssh/authorized_keys; ls -a ~/.ssh; stat -c %a%U ~/.ssh/*")
    lines = done.stdout.splitlines()
    assert lines[0].startswith(f'environment="KEEP=1" {public(now)}'), lines
    assert ".pamx" not in done.stdout and lines[-1] == "600pamxkey"
