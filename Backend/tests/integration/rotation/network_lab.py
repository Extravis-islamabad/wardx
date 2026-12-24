"""Rotation against a simulated network device: real SSH, the real driver and engine."""

from __future__ import annotations

import pytest

from src.core.config import get_settings
from src.rotation.drivers.registry import default_registry
from tests.integration.rotation.fake_cli import FakeCli
from tests.integration.rotation.rotation_support import Lab, put_off_jobs, sql, tag

START = "Start-Passw0rd-1x"  # gitleaks:allow
ADMIN = "Admin-Passw0rd-2y"  # gitleaks:allow
ENABLE = "Enable-Passw0rd-3z"  # gitleaks:allow
USER = "netadmin"


class NetworkLab(Lab):
    def __init__(self, client, admin) -> None:
        super().__init__(client, admin)
        self.registry = default_registry()

    async def boot(self, device: type[FakeCli], **kwargs) -> FakeCli:
        users = kwargs.pop("users", {USER: START, "pamxadmin": ADMIN})
        self.router = await device(users, **kwargs).start()
        resp = await self.client.post(
            "/targets",
            headers=self.admin,
            json={
                "name": f"{device.platform}-{tag()}",
                "address": "127.0.0.1",
                "port": self.router.port,
                "platform": device.platform,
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

    async def helped_by(self, account: dict, username: str, password: str) -> None:
        """Let another administrator of the device reset this account."""
        helper = await self.login(username, password)
        await sql(
            "UPDATE inventory.accounts SET reconcile_account_id = :r WHERE id = :i",
            r=helper["id"],
            i=account["id"],
        )

    async def rotate(self, account: dict, op: str = "rotate") -> dict:
        job = await self.run((await self.request(account["id"], op))["id"])
        # Neither a password nor a hash is ever kept in what the job recorded.
        kept = "".join(f"{s['detail']}{s['transcript']}" for s in job["steps"])
        router = self.router
        secrets = {START, ADMIN, ENABLE, *router.users.values(), *router.saved.values()}
        assert not [s for s in secrets if s in kept]
        assert not [h for h in ("$9$", "$1c$", "0822455D0A16") if h in kept]
        return job


@pytest.fixture(name="netlab")
async def netlab_fixture(client, admin):
    settings = get_settings()
    settings.rotation_enabled = True
    env = NetworkLab(client, admin)
    yield env
    settings.rotation_enabled = False
    await env.router.stop()
    await put_off_jobs()
