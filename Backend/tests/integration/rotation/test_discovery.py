"""Discovery: network scans, account scans on real and fake systems, rules and imports."""

from __future__ import annotations

import asyncio

import asyncssh
import pytest

from src.dependencies.discovery import run_due_discovery
from src.transport import network_scan
from tests.integration.rotation.rotation_support import START, one, sql, tag
from tests.integration.rotation.test_active_directory import ADMIN, HELPER, USER, ad  # noqa: F401
from tests.integration.rotation.test_postgresql import pg, server  # noqa: F401


class Console:
    def __init__(self, client, headers) -> None:
        self.client = client
        self.headers = headers

    async def call(self, method: str, path: str, expect: int = 200, **kw):
        resp = await self.client.request(method, f"/discovery{path}", headers=self.headers, **kw)
        assert resp.status_code == expect, resp.text
        return resp.json().get("data", resp.json())

    async def source(self, expect: int = 201, **body) -> dict:
        body = {"name": f"source-{tag()}", "kind": "accounts", **body}
        return await self.call("POST", "/sources", expect, json=body)

    async def rule(self, expect: int = 201, **body) -> dict:
        body = {"name": f"rule-{tag()}", "kind": "account", "action": "import", **body}
        return await self.call("POST", "/rules", expect, json=body)

    async def scan(self, source: dict) -> dict:
        await self.call("POST", f"/sources/{source['id']}/scan", 202)
        await run_due_discovery()
        return next(s for s in await self.call("GET", "/sources") if s["id"] == source["id"])

    async def found(self, source: dict, **query) -> dict[str, dict]:
        query = {"source_id": source["id"], "page_size": 100, **query}
        rows = await self.call("GET", "/findings", params=query)
        return {r["username"] or f"{r['address']}:{r['port']}": r for r in rows}

    async def bring_in(self, *findings: dict, safe_id: str | None = None) -> dict:
        body = {"ids": [f["id"] for f in findings], "safe_id": safe_id}
        return await self.call("POST", "/findings/import", json=body)


@pytest.fixture
async def console(client, admin):
    yield Console(client, admin)
    await sql("DELETE FROM discovery.rules")
    await sql("DELETE FROM discovery.sources")


async def _greeter(line: bytes):
    async def greet(_, writer):
        writer.write(line)
        await asyncio.sleep(0.2)
        writer.close()

    listener = await asyncio.start_server(greet, "127.0.0.1", 0)
    return listener, listener.sockets[0].getsockname()[1]


async def test_a_network_scan_finds_systems_by_their_greeting(console, monkeypatch):
    monkeypatch.setattr(network_scan, "addresses", lambda _: ["127.0.0.1"])
    cisco, cisco_port = await _greeter(b"SSH-2.0-Cisco-1.25\r\n")
    web, web_port = await _greeter(b"HTTP/1.1 400 Bad Request\r\n")
    source = await console.source(
        kind="network", cidrs=["10.9.0.0/30"], ports=[cisco_port, web_port], interval_hours=24
    )
    assert source["due_at"]
    try:
        after = await console.scan(source)
        assert after["last_ok"] and after["started_at"] is None, after
        assert after["due_at"] > source["due_at"], "the next run is planned"
        found = await console.found(source)
        assert list(found) == [f"127.0.0.1:{cisco_port}"], "a web server is not a system"
        cisco_row = found[f"127.0.0.1:{cisco_port}"]
        assert cisco_row["platform"] == "cisco_ios" and "Cisco-1.25" in cisco_row["detail"]

        assert await console.bring_in(cisco_row) == {"imported": 1, "problems": []}
        target = await one(
            "SELECT platform, protocol, rotation_allowed FROM inventory.targets "
            "WHERE address = '127.0.0.1' AND port = :p",
            p=cisco_port,
        )
        assert dict(target) == {
            "platform": "cisco_ios",
            "protocol": "ssh",
            "rotation_allowed": False,
        }
        again = await console.bring_in(cisco_row)
        assert again["imported"] == 0 and "already in PAMX" in again["problems"][0]
        assert (await console.scan(source))["new_count"] == 0
    finally:
        cisco.close()
        web.close()

    after = await console.scan(source)
    assert after["last_ok"] and "0 found" in after["last_detail"]
    assert (await console.found(source))[f"127.0.0.1:{cisco_port}"]["gone"]


@pytest.mark.parametrize(
    ("cidr", "why"),
    [
        ("10.0.0.0/8", "at most"),
        ("127.0.0.1", "not a network"),
        ("169.254.169.254", "not a network"),
        ("ten", "not an address"),
    ],
)
async def test_ranges_that_are_refused(console, client, cidr, why):
    resp = await client.post(
        "/discovery/sources",
        headers=console.headers,
        json={"name": "bad", "kind": "network", "cidrs": [cidr], "ports": [22]},
    )
    assert resp.status_code == 422 and why in resp.json()["error"]["message"], resp.text


async def test_postgresql_roles_are_found_and_taken_over(console, pg):  # noqa: F811
    boss, plain = await pg.role("SUPERUSER"), await pg.role()
    box = await pg.server()
    boss_account = await pg.login(box, boss)
    source = await console.source(account_id=boss_account["id"])
    assert source["account_label"].startswith(boss)
    after = await console.scan(source)
    assert after["last_ok"], after
    found = await console.found(source)
    assert found[boss]["status"] == "imported" and found[boss]["privileged"]
    assert found[plain]["status"] == "new" and not found[plain]["privileged"]
    assert not [n for n in found if n.startswith("pg_")], "built-in roles cannot log in"

    safe = await pg.safe()
    assert (await console.bring_in(found[plain], safe_id=safe))["imported"] == 1
    account = await one(
        "SELECT id, reconcile_account_id, secret_version FROM inventory.accounts "
        "WHERE username = :u AND safe_id = :s",
        u=plain,
        s=safe,
    )
    assert str(account["reconcile_account_id"]) == boss_account["id"]
    assert account["secret_version"] == 0, "PAMX does not know this password yet"
    job = await pg.go({"id": str(account["id"])}, "reconcile")
    assert (job["status"], job["verify_result"]) == ("succeeded", "verified"), job


async def test_a_domain_gives_accounts_and_computers(console, ad):  # noqa: F811
    box = await ad.boot()
    ad.dc.computers = {
        "FILES-01.corp.example": "Windows Server 2022 Standard",
        "web-01.corp.example": "Ubuntu",
    }
    helper = await ad.login(box, f"CORP\\{HELPER}", ADMIN)
    source = await console.source(account_id=helper["id"])
    assert (await console.scan(source))["last_ok"]
    found = await console.found(source)
    assert found[HELPER]["status"] == "imported", "the same account, written DOMAIN\\name"
    assert found[HELPER]["privileged"] and found[USER]["status"] == "new"
    files, web = found["files-01.corp.example:3389"], found["web-01.corp.example:22"]
    assert (files["platform"], files["protocol"]) == ("windows", "rdp")
    assert (web["platform"], web["protocol"]) == ("linux", "ssh")


async def test_linux_accounts(console, client, admin):
    passwd = (
        "root:x:0:0:root:/root:/bin/bash\n"
        "daemon:x:1:1::/usr/sbin:/usr/sbin/nologin\n"
        "deploy:x:1000:1000::/home/deploy:/bin/bash\n"
        "ops:x:1001:27::/home/ops:/bin/bash\n"
        "app:x:1002:1002::/home/app:/bin/sh\n"
        "\nsudo:x:27:deploy\n"
    )

    class Box(asyncssh.SSHServer):
        def password_auth_supported(self) -> bool:
            return True

        def validate_password(self, username: str, password: str) -> bool:
            logins.append(password)
            return password == START

    def run(process) -> None:
        assert process.command.startswith("getent passwd")
        process.stdout.write(passwd)
        process.exit(0)

    logins: list[str] = []
    key = asyncssh.generate_private_key("ssh-ed25519")
    listener = await asyncssh.create_server(
        Box, "127.0.0.1", 0, server_host_keys=[key], process_factory=run
    )
    body = {"name": f"linux-{tag()}", "address": "127.0.0.1", "platform": "linux"}
    body |= {"protocol": "ssh", "port": listener.sockets[0].getsockname()[1]}
    target = (await client.post("/targets", headers=admin, json=body)).json()["data"]
    body = {"target_id": target["id"], "username": "root", "secret": START}
    account = (await client.post("/accounts", headers=admin, json=body)).json()["data"]

    unpinned = await client.post(
        "/discovery/sources",
        headers=admin,
        json={"name": "unpinned", "kind": "accounts", "account_id": account["id"]},
    )
    assert unpinned.status_code == 422 and "no pinned SSH host key" in unpinned.text
    await sql(
        "UPDATE inventory.targets SET ssh_host_key = :k WHERE id = :i",
        k=key.export_public_key().decode(),
        i=target["id"],
    )
    source = await console.source(account_id=account["id"], interval_hours=1)
    assert (await console.scan(source))["last_ok"]
    found = await console.found(source)
    assert {n: f["privileged"] for n, f in found.items()} == {
        "root": True,
        "deploy": True,
        "ops": True,
        "app": False,
    }

    # A wrong password is tried once, and then only when someone asks.
    await sql("UPDATE inventory.accounts SET secret_version = 0 WHERE id = :i", i=account["id"])
    resp = await client.put(
        f"/accounts/{account['id']}/secret", headers=admin, json={"value": "wrong-now"}
    )
    assert resp.status_code == 200, resp.text
    logins.clear()
    after = await console.scan(source)
    assert after["last_ok"] is False and "refused the login" in after["last_detail"], after
    assert after["due_at"] is None and logins == ["wrong-now"]
    assert "wrong-now" not in after["last_detail"]
    await run_due_discovery()
    assert len(logins) == 1
    listener.close()


async def test_rules_decide_in_order(console, ad):  # noqa: F811
    box = await ad.boot()
    ad.dc.users |= {"svc-app": "x", "svc-old": "x", "jane": "x"}
    helper = await ad.login(box, HELPER, ADMIN)
    safe = await ad.safe()
    await console.rule(422)  # accounts need a folder
    await console.rule(position=1, action="ignore", pattern="*-old")
    await console.rule(position=2, pattern="SVC-*", platform="active_directory", safe_id=safe)
    await console.rule(position=3, pattern="*", privileged_only=True, safe_id=safe)
    source = await console.source(account_id=helper["id"])
    after = await console.scan(source)
    assert after["last_ok"], after
    found = {n: f["status"] for n, f in (await console.found(source)).items()}
    assert found["svc-app"] == found[USER] == "imported"
    assert (found["svc-old"], found["jane"]) == ("ignored", "new")
    assert (await console.scan(source))["last_ok"]
    assert (await console.found(source))["svc-old"]["status"] == "ignored", "it stays ignored"

    # Taken out of PAMX again, it is news again; restored, so is the ignored one.
    old = (await console.found(source))["svc-old"]
    await console.call("POST", "/findings/status", json={"ids": [old["id"]], "status": "new"})
    assert (await console.found(source))["svc-old"]["status"] == "new"


async def test_a_scan_works_with_the_rights_of_whoever_saved_it(
    console,
    client,
    make_user,
    ad,  # noqa: F811
):
    box = await ad.boot()
    account = await ad.login(box, HELPER, ADMIN)
    source = await console.source(account_id=account["id"], interval_hours=1)
    name = f"disc-{tag()}"
    await make_user(name, "user")
    row = await one("SELECT id FROM iam.users WHERE username = :u", u=name)
    await sql(
        "UPDATE discovery.sources SET owner_id = :o WHERE id = :i", o=row["id"], i=source["id"]
    )
    after = await console.scan(source)
    assert after["last_ok"] is False and "may no longer run it" in after["last_detail"]
    assert after["due_at"] is None and not ad.dc.logins


async def test_only_inventory_managers_may_look(client, make_user):
    name = f"aud-{tag()}"
    headers = await make_user(name, "auditor")
    for path in ("sources", "findings", "rules"):
        assert (await client.get(f"/discovery/{path}", headers=headers)).status_code == 403


def test_a_source_scans_no_more_than_it_may():
    assert len(network_scan.addresses(["10.0.0.0/22", "10.0.0.0/24"])) == 1022
    with pytest.raises(network_scan.RangeRefused):
        network_scan.addresses(["10.0.0.0/21", "10.1.0.0/21"])
