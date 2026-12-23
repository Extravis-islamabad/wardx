"""Rotation of accounts whose target has one identity, a pinned TLS certificate."""

from __future__ import annotations

from src.rotation.drivers.registry import default_registry
from tests.integration.rotation.rotation_support import START, Lab, one, tag


class TlsLab(Lab):
    def __init__(self, client, admin) -> None:
        super().__init__(client, admin)
        self.registry = default_registry()
        self.secrets = {START}  # may never appear in what a job recorded

    async def box(self, platform: str, protocol: str, port: int, *, pin: str | None) -> dict:
        """A target; ``pin``: the fingerprint an administrator reads and accepts."""
        resp = await self.client.post(
            "/targets",
            headers=self.admin,
            json={
                "name": f"{platform}-{tag()}",
                "address": "127.0.0.1",
                "port": port,
                "platform": platform,
                "protocol": protocol,
                "rotation_allowed": True,
            },
        )
        assert resp.status_code == 201, resp.text
        box = resp.json()["data"]
        assert box["non_rotatable_reason"] is None
        if pin:
            await self.pin(box, pin)
        return box

    async def pin(self, box: dict, fingerprint: str) -> None:
        url = f"/targets/{box['id']}/tls-cert"
        probe = await self.client.post(f"{url}/probe", headers=self.admin)
        assert probe.status_code == 200, probe.text
        assert probe.json()["data"]["presented_fingerprint"] == fingerprint
        resp = await self.client.post(
            f"{url}/accept", headers=self.admin, json={"fingerprint": fingerprint}
        )
        assert resp.status_code == 200, resp.text

    async def login(self, box: dict, username: str, password: str = START) -> dict:
        return await self.account(password=password, target=box, username=username, on_device=False)

    async def helped_by(self, account: dict, username: str, password: str) -> None:
        helper = await self.login(account["target"], username, password)
        await one(
            "UPDATE inventory.accounts SET reconcile_account_id = :r WHERE id = :i RETURNING id",
            r=helper["id"],
            i=account["id"],
        )

    async def go(self, account: dict, op: str = "rotate") -> dict:
        job = await self.run((await self.request(account["id"], op))["id"])
        kept = "".join(f"{s['detail']}{s['transcript']}" for s in job["steps"])
        new = await self.current(account["id"])
        assert not [s for s in {*self.secrets, new} if s in kept]
        return job
