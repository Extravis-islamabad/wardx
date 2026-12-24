"""Uses two PAMX servers through their load balancer, then takes one away (after up.sh)."""

from __future__ import annotations

import asyncio
import ssl
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path

import asyncssh
import httpx

REPO = Path(__file__).resolve().parents[3]
LB = "10.99.0.1"
ME = "10.99.0.77"  # where this test comes from
USER_PASSWORD = "Ci-Only-Person-1"  # gitleaks:allow
ENV = dict(
    line.split("=", 1)
    for line in (REPO / ".env").read_text().splitlines()
    if "=" in line and not line.startswith("#")
)


def sql(query: str) -> list[str]:
    out = subprocess.run(
        ["docker", "exec", "shared-db", "psql", "-U", "wardx", "-d", "wardx", "-qAtc", query],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    return out.stdout.split()


async def until(what: str, check: Callable[[], Awaitable], limit: float = 60):
    end, last = time.monotonic() + limit, None
    while time.monotonic() < end:
        try:
            if last := await check():
                print(f"ok: {what}", flush=True)
                return last
        except (OSError, asyncssh.Error, httpx.HTTPError, AssertionError, TimeoutError) as exc:
            last = exc
        await asyncio.sleep(1)
    raise SystemExit(f"FAILED: {what} (last: {last!r})")


class Pamx:
    def __init__(self) -> None:
        trust = ssl.create_default_context(cafile=str(REPO / "lb.crt"))
        self.http = httpx.AsyncClient(
            base_url=f"https://{LB}/api/v1",
            timeout=20,
            transport=httpx.AsyncHTTPTransport(verify=trust, local_address=ME),
        )
        self.known = REPO / "known_hosts"

    async def call(self, method: str, path: str, status: int = 200, **json):
        resp = await self.http.request(method, path, **({"json": json} if json else {}))
        assert resp.status_code == status, f"{method} {path}: {resp.status_code} {resp.text}"
        return resp.json().get("data")

    async def sign_in(self) -> None:
        got = await self.call(
            "POST",
            "/auth/login",
            username="admin",
            password=ENV["WARDX_BOOTSTRAP_ADMIN_PASSWORD"],
        )
        self.http.headers["Authorization"] = f"Bearer {got['access_token']}"

    async def session(self) -> asyncssh.SSHClientConnection:
        """A person's SSH session through the load balancer, with the host key checked."""
        conn = await asyncssh.connect(
            LB, 2222, local_addr=(ME, 0),
            username="netops%wardx_rot_sess%linux", password=USER_PASSWORD,
            known_hosts=str(self.known), client_keys=None, agent_path=None, config=None,
            preferred_auth="password",
        )  # fmt: skip
        done = await asyncio.wait_for(conn.run("echo reached-$((40+2))"), 30)
        assert "reached-42" in (done.stdout or ""), (done.stdout, done.stderr)
        return conn

    async def on_both(self) -> bool:
        """Sessions at the same time are spread over the servers."""
        start = sql("SELECT now()::timestamp(0) - interval '1 second'")
        open_now = [await self.session() for _ in range(4)]
        nodes = sql(
            "SELECT DISTINCT gateway_node FROM access.sessions "
            f"WHERE started_at >= '{' '.join(start)}'"
        )
        for conn in open_now:
            conn.close()
        assert sorted(nodes) == ["pamx-1", "pamx-2"], nodes
        return True


async def engine(pamx: Pamx, key: Path, login: str) -> None:
    """The service a site's machine runs: dials in again whenever it is cut off."""
    while True:
        ssh = await asyncio.create_subprocess_exec(
            "ssh", "-N", "-T", "-F", "none", "-i", str(key), "-o", "StrictHostKeyChecking=yes",
            "-o", f"UserKnownHostsFile={pamx.known}", "-o", "ExitOnForwardFailure=yes",
            "-o", "IdentitiesOnly=yes", "-R", "1080", "-p", "2222", "-l", login, LB,
            stdin=asyncio.subprocess.DEVNULL,
        )  # fmt: skip
        try:
            await ssh.wait()
        except asyncio.CancelledError:
            ssh.kill()
            raise
        await asyncio.sleep(2)


async def main() -> None:
    pamx = Pamx()
    await pamx.sign_in()
    await pamx.call("POST", "/users", 201, username="netops", password=USER_PASSWORD, role="user")
    target = await pamx.call(
        "POST", "/targets", 201,
        name="linux", address=LB, port=2242, platform="linux", protocol="ssh",
    )  # fmt: skip
    key = await pamx.call("POST", f"/targets/{target['id']}/host-key/probe")
    await pamx.call(
        "POST",
        f"/targets/{target['id']}/host-key/accept",
        fingerprint=key["presented_fingerprint"],
    )
    await pamx.call(
        "POST", "/accounts", 201,
        target_id=target["id"], username="wardx_rot_sess", secret=ENV["WARDX_S3_SECRET_KEY"],
    )  # fmt: skip
    shared = subprocess.run(
        ["sudo", "ssh-keygen", "-y", "-f", str(REPO / "ha-keys" / "gateway_host_key")],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    pamx.known.write_text(f"[{LB}]:2222 {shared}")

    await until("sessions on both servers, one host key", pamx.on_both)
    seen = sql(
        "SELECT DISTINCT source_ip FROM audit.events WHERE source_ip IS NOT NULL "
        "AND actor_name IN ('admin', 'netops')"
    )
    assert seen == [ME], f"the audit trail shows {seen}, not where people came from"
    print("ok: people's own addresses, through the console and SSH")

    # A site's engine is connected to one server; both have to reach the site.
    site = await pamx.call("POST", "/sites", 201, name="branch")
    own = asyncssh.generate_private_key("ssh-ed25519")
    key_file = REPO / "engine_key"
    key_file.touch(0o600)
    key_file.write_bytes(own.export_private_key("openssh"))
    site = await pamx.call(
        "POST", f"/sites/{site['id']}/engines", 201,
        name="pc", public_key=own.export_public_key("openssh").decode(),
    )  # fmt: skip
    where = f"/sites/{site['id']}/engines/{site['engines'][0]['id']}/setup"
    login = (await pamx.call("GET", where))["login"]
    dialling = asyncio.create_task(engine(pamx, key_file, login))
    await pamx.call("PATCH", f"/targets/{target['id']}", site_id=site["id"])

    async def probed() -> bool:
        for _ in range(4):
            await pamx.call("POST", f"/targets/{target['id']}/host-key/probe")
        return True

    await until("both servers' consoles reach the site", probed)
    await until("sessions into the site from both servers", pamx.on_both)

    # What a deployment does first on a server without a database of its own.
    dumped = subprocess.run(
        ["docker", "compose", "-p", "first", "exec", "-T", "db", "sh", "-c",
         'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB" | wc -c'],
        cwd=REPO, capture_output=True, text=True, check=True,
    )  # fmt: skip
    assert int(dumped.stdout) > 100_000, dumped
    print("ok: a backup through the shared database")

    # The server the engine is connected to disappears.
    held = [
        name
        for name, project in (("pamx-1", "first"), ("pamx-2", "second"))
        if "site_engine_connected" in logs(project)
    ]
    gone = held[-1] if held else "pamx-2"
    left = "pamx-1" if gone == "pamx-2" else "pamx-2"
    project = "second" if gone == "pamx-2" else "first"
    print(f"taking {gone} away")
    ids = subprocess.run(
        ["docker", "ps", "-q", "--filter", f"label=com.docker.compose.project={project}"],
        capture_output=True, text=True, check=True,
    ).stdout.split()  # fmt: skip
    subprocess.run(["docker", "kill", *ids], check=True, capture_output=True)

    async def signed_in_still() -> bool:
        for _ in range(4):
            await pamx.call("GET", "/auth/me")
        return True

    async def works() -> bool:
        (await pamx.session()).close()
        return True

    async def leads() -> bool:
        cluster = await pamx.call("GET", "/health/cluster")
        return cluster["leader"]["node"] == left and cluster["leader"]["fresh"]

    await until("the console works, with the same sign-in", signed_in_still)
    await until("sessions into the site work again", works, 90)
    await until(f"{left} leads the scheduled work", leads, 90)
    dialling.cancel()
    await asyncio.gather(dialling, return_exceptions=True)
    await pamx.http.aclose()


def logs(project: str) -> str:
    return subprocess.run(
        ["docker", "logs", f"{project}-gateway-1"], capture_output=True, text=True, check=True
    ).stdout


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
