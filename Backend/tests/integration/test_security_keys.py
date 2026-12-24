"""Security keys as the second step, alone and beside an authenticator app."""

from __future__ import annotations

import pytest

from src.core import totp
from tests.integration.fake_key import FakeKey
from tests.integration.safes_support import tag

pytestmark = pytest.mark.asyncio(loop_scope="session")

HERE = "https://pamx.example"


async def call(client, path, headers=None, expect=200, origin=HERE, **body) -> dict:
    sent = {**(headers or {}), **({"Origin": origin} if origin else {})}
    resp = await client.post(path, headers=sent, json=body)
    assert resp.status_code == expect, resp.text
    return resp.json().get("data") or resp.json().get("error") or {}


async def add(client, headers, key: FakeKey, name="blue key", **proof) -> tuple[dict, dict]:
    """(what the server said, headers that still work)."""
    asked = await call(client, "/auth/mfa/keys/begin", headers, **proof)
    answer = key.make(asked["options"], HERE)
    said = await call(
        client,
        "/auth/mfa/keys",
        headers,
        201,
        name=name,
        challenge_id=asked["challenge_id"],
        response=answer,
    )
    if said["tokens"]:
        headers = {"Authorization": f"Bearer {said['tokens']['access_token']}"}
    return said, headers


async def confirmed(client, headers, key: FakeKey) -> dict:
    asked = await call(client, "/auth/mfa/confirm", headers)
    return {"challenge_id": asked["challenge_id"], "response": key.sign(asked["options"], HERE)}


async def password_step(client, name) -> dict:
    login = {"username": name, "password": f"User-Passw0rd-{name}"}
    data = (await client.post("/auth/login", json=login)).json()["data"]
    assert data["mfa_required"] and data["access_token"] is None
    return data


async def sign_in(client, name, key: FakeKey, expect=200, shown=HERE, change=None) -> dict:
    token = (await password_step(client, name))["mfa_token"]
    asked = await call(client, "/auth/mfa/verify/key", mfa_token=token)
    answer = key.sign(asked["options"], shown)
    if change:
        change(answer)
    signed = {"challenge_id": asked["challenge_id"], "response": answer}
    return await call(client, "/auth/mfa/verify", None, expect, mfa_token=token, key=signed)


async def test_a_key_alone(client, make_user):
    name = f"key-{tag()}"
    before, key = await make_user(name), FakeKey()
    said, now = await add(client, before, key)
    assert len(said["recovery_codes"]) == 10
    # Sessions without a second step are over.
    assert (await client.get("/auth/me", headers=before)).status_code == 401
    status = (await client.get("/auth/mfa", headers=now)).json()["data"]
    assert status["enabled"] and not status["app"] and not status["pending"]
    listed = (await client.get("/auth/mfa/keys", headers=now)).json()["data"]
    assert [(k["name"], k["host"]) for k in listed] == [("blue key", "pamx.example")]

    assert (await password_step(client, name))["mfa_methods"] == ["key"]
    assert (await sign_in(client, name, key))["access_token"]
    # A made-up code is no way round it; a recovery code is.
    token = (await password_step(client, name))["mfa_token"]
    await call(client, "/auth/mfa/verify", None, 401, mfa_token=token, code="123456")
    recovery = said["recovery_codes"][0]
    assert await call(client, "/auth/mfa/verify", mfa_token=token, code=recovery)

    # The only second step cannot be removed, but all of it can be turned off.
    remove = f"/auth/mfa/keys/{listed[0]['id']}/remove"
    await call(client, remove, now, 409, key=await confirmed(client, now, key))
    await call(client, "/auth/mfa/disable", now, 401, code="123456")
    await call(client, "/auth/mfa/disable", now, key=await confirmed(client, now, key))
    assert (await client.get("/auth/mfa/keys", headers=now)).json()["data"] == []


async def test_answers_that_are_refused(client, make_user):
    name = f"key-{tag()}"
    key = FakeKey()
    _, headers = await add(client, await make_user(name), key)

    def spoil(answer):
        answer["response"]["signature"] = answer["response"]["signature"][:-4] + "AAAA"

    # Signed for a page that looks alike, by another signature, by a key with an old counter.
    await sign_in(client, name, key, 401, shown="https://pamx.examp1e")
    await sign_in(client, name, key, 401, change=spoil)
    await sign_in(client, name, key)
    key.count -= 2
    await sign_in(client, name, key, 401)
    key.count += 5

    # An answer counts once, for its own user and purpose.
    signed = await confirmed(client, headers, key)
    token = (await password_step(client, name))["mfa_token"]
    await call(client, "/auth/mfa/verify", None, 401, mfa_token=token, key=signed)
    await call(client, "/auth/mfa/recovery-codes", headers, key=signed)
    await call(client, "/auth/mfa/recovery-codes", headers, 401, key=signed)

    # Keys work only at the address they were made at, and never on a bare IP address.
    for origin in ("https://other.example", "https://10.0.0.5", "http://pamx.example", None):
        await call(client, "/auth/mfa/verify/key", None, 422, origin, mfa_token=token)
    await call(client, "/auth/mfa/verify/key", None, 401, mfa_token="nonsense")


async def test_beside_an_app_and_with_proof(client, make_user):
    name = f"key-{tag()}"
    headers, key = await make_user(name), FakeKey()
    seed = (await call(client, "/auth/mfa/setup", headers))["secret"]
    step = totp.current_step()
    data = await call(client, "/auth/mfa/enable", headers, code=totp.code_at(seed, step - 1))
    headers = {"Authorization": f"Bearer {data['tokens']['access_token']}"}

    # A stolen session cannot add a key of its own.
    await call(client, "/auth/mfa/keys/begin", headers, 401)
    await call(client, "/auth/mfa/keys/begin", headers, 401, code="000000")
    said, headers = await add(client, headers, key, code=data["recovery_codes"][0])
    assert said["recovery_codes"] == [] and said["tokens"] is None
    assert (await password_step(client, name))["mfa_methods"] == ["app", "key"]
    assert await sign_in(client, name, key)

    # The same key twice, and somebody else's.
    asked = await call(
        client, "/auth/mfa/keys/begin", headers, key=await confirmed(client, headers, key)
    )
    assert asked["options"]["excludeCredentials"]
    body = {"name": "again", "challenge_id": asked["challenge_id"]}
    answer = key.make(asked["options"], HERE)
    await call(client, "/auth/mfa/keys", headers, 409, **body, response=answer)

    listed = (await client.get("/auth/mfa/keys", headers=headers)).json()["data"]
    remove = f"/auth/mfa/keys/{listed[0]['id']}/remove"
    await call(client, remove, headers, code=data["recovery_codes"][1])
    assert (await password_step(client, name))["mfa_methods"] == ["app"]


async def test_an_app_after_a_key(client, make_user):
    name = f"key-{tag()}"
    key = FakeKey()
    _, headers = await add(client, await make_user(name), key)
    await call(client, "/auth/mfa/setup", headers, 401)
    seed = await call(client, "/auth/mfa/setup", headers, key=await confirmed(client, headers, key))
    # Until it is confirmed the key goes on alone.
    assert (await password_step(client, name))["mfa_methods"] == ["key"]
    code = totp.code_at(seed["secret"], totp.current_step())
    data = await call(client, "/auth/mfa/enable", headers, code=code)
    assert data["recovery_codes"] == []
    assert (await password_step(client, name))["mfa_methods"] == ["app", "key"]


async def test_guessing_with_a_stolen_session_locks(client, make_user):
    name = f"key-{tag()}"
    _, headers = await add(client, await make_user(name), FakeKey())
    for _ in range(5):
        await call(client, "/auth/mfa/disable", headers, 401, code="123456")
    resp = await client.post("/auth/mfa/disable", headers=headers, json={"code": "123456"})
    assert "locked" in resp.json()["error"]["message"]


async def test_a_reset_takes_the_keys_too(client, admin, make_user):
    name = f"key-{tag()}"
    _, headers = await add(client, await make_user(name), FakeKey())
    user = (await client.get("/auth/me", headers=headers)).json()["data"]
    resp = await client.post(f"/users/{user['id']}/mfa/reset", headers=admin)
    assert resp.status_code == 200, resp.text
    login = {"username": name, "password": f"User-Passw0rd-{name}"}
    got = (await client.post("/auth/login", json=login)).json()["data"]
    assert got["access_token"] and not got["mfa_required"]
