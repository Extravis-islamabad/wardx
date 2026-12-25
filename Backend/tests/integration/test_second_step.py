"""The company's own system for the second step: RADIUS and Duo."""

from __future__ import annotations

import asyncio

import asyncssh
import pytest

from src.core import fips, totp
from src.transport import webhook
from src.transport.second_step import duo, radius
from src.transport.tickets.https_client import HttpsClient
from tests.integration.approvals_support import run_sql
from tests.integration.fake_second_step import DUO_KEYS, SHARED, FakeDuo, FakeRadius
from tests.integration.safes_support import tag

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
async def clean(app, monkeypatch):
    monkeypatch.setattr(webhook, "refused", lambda _: False)
    yield
    await run_sql("DELETE FROM iam.second_step_provider")


def no_radius_in_fips_mode() -> None:
    if fips.enabled():
        pytest.skip("RADIUS is not offered in FIPS mode: it rests on MD5")


@pytest.fixture
async def server(clean, tmp_path):
    no_radius_in_fips_mode()
    async with FakeRadius(tmp_path) as fake:
        yield fake


@pytest.fixture
async def fake_duo(clean, monkeypatch):
    async with FakeDuo() as fake:
        monkeypatch.setattr(duo, "_client", lambda _: HttpsClient(fake.url, fake.cert.cert_pem))
        yield fake


async def save(client, admin, expect=200, **body) -> dict:
    # Only for the user role, so that the administrator of the other tests goes on as before.
    body = {"name": "Token server", "roles": ["user"], **body}
    resp = await client.put("/second-step", headers=admin, json=body)
    assert resp.status_code == expect, resp.text
    return resp.json().get("data") or resp.json()["error"]


def radius_body(server, **more) -> dict:
    shape = {"kind": "radius", "servers": [server.address], "push_word": "push"}
    return {**shape, "timeout_seconds": 3, "secret": SHARED, **more}


def duo_body(**more) -> dict:
    keys = {"client_id": DUO_KEYS[0], "secret": DUO_KEYS[1]}
    return {
        "kind": "duo",
        "name": "Duo",
        "api_host": "api-1a2b3c4d.duosecurity.com",
        **keys,
        **more,
    }


async def half(client, name) -> dict:
    login = {"username": name, "password": f"User-Passw0rd-{name}"}
    resp = await client.post("/auth/login", json=login)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def second(client, name=None, expect=200, token=None, **answer) -> dict:
    token = token or (await half(client, name))["mfa_token"]
    resp = await client.post("/auth/mfa/verify", json={"mfa_token": token, **answer})
    assert resp.status_code == expect, resp.text
    return resp.json().get("data") or resp.json()["error"]


async def test_radius_in_the_console(client, admin, make_user, server):
    name = f"rad-{tag()}"
    await make_user(name)
    shown = await save(client, admin, **radius_body(server))
    assert "secret" not in shown and SHARED not in str(shown)

    asked = await half(client, name)
    assert asked["mfa_methods"] == ["push", "passcode"] and asked["mfa_provider"] == "Token server"
    assert asked["access_token"] is None
    data = await second(client, name, code="246810")
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    status = (await client.get("/auth/mfa", headers=headers)).json()["data"]
    assert status["provider"] == "Token server" and not status["enabled"]
    assert (await second(client, name, push=True))["access_token"]
    assert server.asked[-2:] == [(name, "246810"), (name, "push")]

    assert "Wrong token" in (await second(client, name, 401, code="111111"))["message"]
    server.approves = False
    await second(client, name, 401, push=True)
    server.approves = True
    # A packet that gets lost is sent again.
    server.drops = 1
    await save(client, admin, **radius_body(server, timeout_seconds=12))
    assert (await second(client, name, code="246810"))["access_token"]


async def test_a_challenge(client, admin, make_user, server):
    name = f"rad-{tag()}"
    await make_user(name)
    await save(client, admin, **radius_body(server))
    more = await second(client, name, code="more")
    # Nothing a terminal would act on.
    assert more["mfa_prompt"] == "Your [31m colour?" and more["access_token"] is None
    await second(client, token=more["mfa_token"], expect=401, code="red")
    assert (await second(client, token=more["mfa_token"], code="blue"))["access_token"]


async def test_wrong_codes_lock_even_with_the_password_in_between(client, admin, make_user, server):
    name = f"rad-{tag()}"
    await make_user(name)
    await save(client, admin, **radius_body(server))
    for _ in range(5):
        await second(client, name, 401, code="111111")
    login = {"username": name, "password": f"User-Passw0rd-{name}"}
    assert "locked" in (await client.post("/auth/login", json=login)).json()["error"]["message"]

    # All at once is no way round it.
    name = f"rad-{tag()}"
    await make_user(name)
    token, before = (await half(client, name))["mfa_token"], len(server.asked)
    body = {"mfa_token": token, "code": "222222"}
    await asyncio.gather(*(client.post("/auth/mfa/verify", json=body) for _ in range(9)))
    assert len(server.asked) - before <= 5


async def test_down_means_out_but_for_ones_own(client, admin, make_user, server, tmp_path):
    name = f"rad-{tag()}"
    headers = await make_user(name)
    seed = (await client.post("/auth/mfa/setup", headers=headers)).json()["data"]["secret"]
    code = totp.code_at(seed, totp.current_step() - 1)
    done = await client.post("/auth/mfa/enable", headers=headers, json={"code": code})
    assert done.status_code == 200
    other = f"rad-{tag()}"
    await make_user(other)

    await save(client, admin, **radius_body(server))
    server.signs = False  # as an unpatched server, or a forger
    for _ in range(6):  # nobody is locked for that
        error = await second(client, other, 503, code="246810")
    assert "cannot be asked" in error["message"]
    problem = (await client.get("/second-step", headers=admin)).json()["data"]["last_problem"]
    assert "Message-Authenticator" in problem
    asked = await half(client, name)
    assert asked["mfa_methods"] == ["app", "push", "passcode"]
    now = totp.code_at(seed, totp.current_step())
    assert (await second(client, token=asked["mfa_token"], code=now))["access_token"]

    # The second server is asked when the first says nothing.
    server.signs = True
    async with FakeRadius(tmp_path) as silent:
        silent.drops = 99
        both = radius_body(server, servers=[silent.address, server.address])
        await save(client, admin, **both)
        assert (await second(client, other, code="246810"))["access_token"]


async def test_settings(client, admin, make_user, server):
    body = radius_body(server)
    await save(client, admin, 422, **{**body, "servers": []})
    await save(client, admin, 422, **{**body, "servers": ["not a host"]})
    await save(client, admin, 422, **{**body, "secret": None})
    # Not for oneself without a way in of one's own.
    assert "apply to you" in (await save(client, admin, 409, **{**body, "roles": []}))["message"]
    await save(client, admin, **body)
    await save(client, admin, **{**body, "secret": None, "name": "Other name"})
    # The stored secret does not go to another address.
    await save(client, admin, 422, **{**body, "secret": None, "servers": ["10.0.0.9"]})

    async def test(code) -> str:
        resp = await client.post("/second-step/test", headers=admin, json={"code": code})
        assert resp.status_code == 200, resp.text
        return resp.json()["data"]["message"]

    assert "works" in await test("246810") and "refused" in await test("1")
    assert "colour" in await test("more")
    user = await make_user(f"rad-{tag()}")
    for call in (client.get, client.delete):
        assert (await call("/second-step", headers=user)).status_code in (401, 403)
    assert (await client.delete("/second-step", headers=admin)).status_code == 200
    assert (await client.get("/second-step", headers=admin)).json()["data"] is None


async def test_duo(client, admin, make_user, fake_duo):
    name = f"duo-{tag()}"
    await make_user(name)
    await save(client, admin, 422, **duo_body(api_host="duo.example.com"))
    await save(client, admin, **duo_body())
    fake_duo.waits = 2
    assert (await second(client, name, push=True))["access_token"]
    assert [c for c, _ in fake_duo.calls] == ["preauth", "auth", *["auth_status"] * 3]
    assert (await second(client, name, code="135790"))["access_token"]
    assert "Incorrect" in (await second(client, name, 401, code="000000"))["message"]
    fake_duo.phone = "fraud"
    assert "fraud" in (await second(client, name, 401, push=True))["message"]
    fake_duo.person = "enroll"
    assert "not set up" in (await second(client, name, 401, push=True))["message"]
    fake_duo.person = "deny"
    await second(client, name, 401, code="135790")
    await run_sql(f"UPDATE iam.users SET locked_until = NULL WHERE username = '{name}'")  # noqa: S608
    # A wrong secret key is not the person's fault.
    await save(client, admin, **duo_body(secret="wrong-key-wrong-key"))
    await second(client, name, 503, push=True)


class _Terminal(asyncssh.SSHClient):
    def __init__(self, *answers: str) -> None:
        self.answers, self.prompts = list(answers), []

    def kbdint_auth_requested(self) -> str:
        return ""

    def kbdint_challenge_received(self, name, instructions, lang, prompts):
        self.prompts += [p for p, _ in prompts]
        return [self.answers.pop(0) for _ in prompts]


async def test_ssh(client, admin, make_user, gateway, server):
    name = f"rad-{tag()}"
    await make_user(name)
    await save(client, admin, **radius_body(server))

    async def connect(*answers) -> list[str]:
        terminal = _Terminal(f"User-Passw0rd-{name}", *answers)
        async with asyncssh.connect(
            "127.0.0.1",
            gateway.port,
            username=f"{name}%x%y",
            known_hosts=None,
            client_keys=None,
            agent_path=None,
            config=None,
            client_factory=lambda: terminal,
            preferred_auth="keyboard-interactive",
        ):
            return terminal.prompts

    assert "Enter to be asked on your phone" in (await connect(""))[1]
    assert (await connect("more", "blue"))[2] == "Your [31m colour?: "
    with pytest.raises((asyncssh.PermissionDenied, asyncssh.DisconnectError, IndexError)):
        await connect("111111")


async def test_what_is_signed_is_what_duo_signs():
    """The values are from Duo's own client (duo-client 5.7.0)."""
    said = {
        "date": "Tue, 21 Aug 2012 17:29:18 -0000",
        "host": "api-1a2b3c4d.duosecurity.com",
    }
    body = b'{"factor":"push","username":"ali"}'
    path = "/auth/v2/auth"
    post = duo.signature("k" * 40, method="POST", path=path, query="", body=body, **said)
    assert post.startswith("b397a0c0c36e007f749bd8ce379f36f2b950a8d23d44015080e8e5a4f9dd53d9")
    query = "txid=a%20b~1"
    get = duo.signature(
        "k" * 40, method="GET", path=f"{path}_status", query=query, body=b"", **said
    )
    assert get.startswith("c27ae091a7cc9d1bbe960bbc7a9017855d5bcc9defe20b59aed306efee89f88e")


async def test_radius_details():
    no_radius_in_fips_mode()
    assert radius.parse_server("radius.example") == ("radius.example", 1812)
    assert radius.parse_server("[fd00::1]:1645") == ("fd00::1", 1645)
    for bad in ("", "a b", "host:0", "host:x", "[fd00::1", "http://x"):
        with pytest.raises(ValueError):
            radius.parse_server(bad)
    sent = radius.request(radius.Question("ali", "", "10.0.0.1"), b"s3cret")
    assert len(sent) == int.from_bytes(sent[2:4], "big") and sent[20] == 80
    for rubbish in (b"", bytes(20), sent, sent[:2] + b"\xff\xff" + sent[4:]):
        assert radius.answer(rubbish, sent, b"s3cret") is None
