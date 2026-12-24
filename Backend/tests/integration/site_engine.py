"""A site with a real engine: the OpenSSH client of this machine, dialled in to a gateway."""

from __future__ import annotations

import asyncio
import os
import shutil

import asyncssh
import pytest

from tests.integration.safes_support import tag

needs_ssh = pytest.mark.skipif(shutil.which("ssh") is None, reason="no OpenSSH client here")


class SiteLab:
    def __init__(self, client, admin, gateway, folder) -> None:
        self.client, self.admin, self.gateway, self.folder = client, admin, gateway, folder
        self.key = asyncssh.generate_private_key("ssh-ed25519")
        self.site: dict = {}
        self.setup: dict = {}
        self._ssh: asyncio.subprocess.Process | None = None

    async def call(self, method: str, path: str, status: int = 200, **json):
        resp = await self.client.request(
            method, path, headers=self.admin, **({"json": json} if json else {})
        )
        assert resp.status_code == status, resp.text
        return resp.json().get("data")

    async def create(self) -> SiteLab:
        site = await self.call("POST", "/sites", 201, name=f"site-{tag()}")
        public = self.key.export_public_key("openssh").decode()
        self.site = await self.call(
            "POST", f"/sites/{site['id']}/engines", 201, name="pc", public_key=public
        )
        engine = self.site["engines"][0]
        self.setup = await self.call("GET", f"/sites/{site['id']}/engines/{engine['id']}/setup")
        return self

    async def look(self) -> dict:
        return next(s for s in await self.call("GET", "/sites") if s["id"] == self.site["id"])

    async def dial(self, *extra: str, known_host: str | None = None) -> None:
        """As the console tells people to run it (SITES.md)."""
        key, known = self.folder / f"key-{tag()}", self.folder / f"known-{tag()}"
        fd = os.open(key, os.O_WRONLY | os.O_CREAT, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(self.key.export_private_key("openssh"))
        host_key = (known_host or self.setup["known_host"]).split(" ", 1)[1]
        known.write_text(f"[127.0.0.1]:{self.gateway.port} {host_key}\n")
        options = ["StrictHostKeyChecking=yes", "ExitOnForwardFailure=yes", "IdentitiesOnly=yes"]
        options += [f"UserKnownHostsFile={known.as_posix()}", "ServerAliveInterval=15", *extra]
        self._ssh = await asyncio.create_subprocess_exec(
            "ssh", "-N", "-T", "-F", "none", "-i", key.as_posix(),
            *(part for option in options for part in ("-o", option)),
            "-R", "1080", "-p", str(self.gateway.port), "-l", self.setup["login"], "127.0.0.1",
            stdin=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        )  # fmt: skip

    async def online(self, wanted: bool = True) -> dict:
        for _ in range(100):
            if (site := await self.look())["online"] is wanted:
                return site
            await asyncio.sleep(0.1)
        raise AssertionError(f"the site did not go {'on' if wanted else 'off'}line")

    async def ended(self) -> str:
        """What ssh said, once it is over."""
        async with asyncio.timeout(15):
            return (await self._ssh.communicate())[1].decode()

    async def hang_up(self) -> None:
        if self._ssh is not None and self._ssh.returncode is None:
            self._ssh.kill()
            await self._ssh.wait()

    async def move(self, target_id: str) -> None:
        await self.call("PATCH", f"/targets/{target_id}", site_id=self.site["id"])
