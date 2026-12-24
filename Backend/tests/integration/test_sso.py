"""Signing in through an identity provider, by OpenID Connect and by SAML."""

from __future__ import annotations

import base64
import copy
import hashlib
import secrets
import time

import asyncssh
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from src.transport import webhook
from src.transport.sso import oidc
from tests.conftest import ADMIN_PASSWORD
from tests.integration.approvals_support import run_sql
from tests.integration.fake_idp import CLIENT, FakeOidc, FakeSaml
from tests.integration.safes_support import grant, new_safe, tag
from tests.integration.tenant_support import add_company

pytestmark = pytest.mark.asyncio(loop_scope="session")

CONSOLE = "https://pamx.example"


@pytest.fixture
async def idp(monkeypatch, app):
    monkeypatch.setattr(webhook, "refused", lambda _: False)
    oidc.forget()
    async with FakeOidc() as fake:
        yield fake
    await run_sql("DELETE FROM iam.sso_providers")


@pytest.fixture
async def saml(app):
    yield FakeSaml()
    await run_sql("DELETE FROM iam.sso_providers")


async def save(client, admin, expect=201, provider_id=None, **body) -> dict:
    how = (client.put, f"/sso-providers/{provider_id}") if provider_id else None
    send, path = how or (client.post, "/sso-providers")
    resp = await send(path, headers=admin, json={"console_url": CONSOLE, **body})
    assert resp.status_code == expect, resp.text
    return resp.json().get("data") or resp.json()["error"]


def oidc_body(idp, **more) -> dict:
    return {
        "name": f"oidc-{tag()}",
        "kind": "oidc",
        "issuer": idp.url,
        "client_id": CLIENT[0],
        "client_secret": CLIENT[1],
        "ca_pem": idp.cert.cert_pem,
        "claim_username": "preferred_username",
        "claim_email": "email",
        "claim_groups": "groups",
        "default_role": "user",
        **more,
    }


def saml_body(saml, **more) -> dict:
    return {
        "name": f"saml-{tag()}",
        "kind": "saml",
        "issuer": saml.entity,
        "sign_in_url": saml.sign_in,
        "certificates": saml.certificate(),
        "claim_email": "mail",
        "claim_groups": "groups",
        "default_role": "user",
        **more,
    }


async def start(client, provider, company=None) -> tuple[str, str]:
    """(where the browser goes, the secret it keeps)."""
    verifier = secrets.token_urlsafe(40)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    resp = await client.post(
        f"/auth/sso/{provider['id']}/start", json={"challenge": challenge, "company": company}
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["url"], verifier


def code_of(resp) -> str:
    assert resp.status_code == 303, resp.text
    where, _, code = resp.headers["location"].partition("#sso=")
    assert where == "/login"
    return code


async def finish(client, code, verifier, expect=200) -> dict:
    resp = await client.post("/auth/sso/finish", json={"code": code, "verifier": verifier})
    assert resp.status_code == expect, resp.text
    return resp.json()["data"] if expect == 200 else resp.json()["error"]


async def by_oidc(client, idp, provider, expect=200, company=None, **claims) -> dict:
    idp.claims = claims
    url, verifier = await start(client, provider, company)
    back = await client.get("/auth/sso/callback", params=idp.approve(url))
    return await finish(client, code_of(back), verifier, expect)


async def by_saml(client, saml, provider, expect=200, **how) -> dict:
    url, verifier = await start(client, provider)
    back = await client.post("/auth/sso/acs", data=saml.answer(url, **how))
    return await finish(client, code_of(back), verifier, expect)


async def me(client, tokens) -> dict:
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    resp = await client.get("/auth/me", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


# ── OpenID Connect ──


async def test_oidc_signs_in_and_follows_groups(client, admin, idp):
    provider = await save(
        client,
        admin,
        **oidc_body(
            idp,
            default_role=None,
            role_mappings=[{"group": "Net-Ops", "role": "approver"}],
        ),
    )
    assert "secret" not in str(provider)
    shown = (await client.get("/auth/sso")).json()["data"]
    assert shown == [{"id": provider["id"], "name": provider["name"]}]

    name = f"olga-{tag()}"
    who = {"sub": f"s-{name}", "preferred_username": name, "email": "olga@example.com"}
    tokens = await by_oidc(client, idp, provider, **who, groups=["net-ops", "other"])
    user = await me(client, tokens)
    assert (user["username"], user["role"], user["auth_source"]) == (name, "approver", "sso")
    assert user["email"] == "olga@example.com"

    # A new name there is still the same person here.
    changed = {**who, "preferred_username": "someone-else"}
    again = await me(client, await by_oidc(client, idp, provider, **changed, groups=["net-ops"]))
    assert (again["id"], again["username"]) == (user["id"], name)

    # Out of the group: no longer in, and the administrator sees why.
    error = await by_oidc(client, idp, provider, 401, **who, groups=["other"])
    assert error["message"] == "None of your groups may use PAMX"
    listed = (await client.get("/sso-providers", headers=admin)).json()["data"][0]
    assert listed["last_problem"] == error["message"] and listed["people"] == 1

    # No password works for such a person.
    resp = await client.post("/auth/login", json={"username": name, "password": "!sso"})
    assert resp.status_code == 401


async def test_oidc_asks_for_claims_the_token_lacks(client, admin, idp):
    provider = await save(client, admin, **oidc_body(idp))
    idp.userinfo = {"sub": "s-9", "preferred_username": f"ute-{tag()}"}
    assert await by_oidc(client, idp, provider, sub="s-9")
    # Somebody else's user info is not taken.
    idp.userinfo["sub"] = "s-10"
    error = await by_oidc(client, idp, provider, 401, sub="s-9")
    assert "sent no preferred_username" in error["message"]


@pytest.mark.parametrize(
    ("claims", "says"),
    [
        ({"aud": "another-app"}, "not valid"),
        ({"iss": "https://elsewhere.example"}, "not valid"),
        ({"exp": int(time.time()) - 600}, "not valid"),
        ({"nonce": "of-another-sign-in"}, "another sign-in"),
        ({"aud": [CLIENT[0], "x"], "azp": "x"}, "another application"),
        ({"preferred_username": "acme/root%x"}, "cannot use the user name"),
        ({"preferred_username": "admin"}, "already is a PAMX user"),
    ],
)
async def test_oidc_tokens_that_are_refused(client, admin, idp, claims, says):
    provider = await save(client, admin, **oidc_body(idp))
    who = {"sub": "s-1", "preferred_username": f"p-{tag()}", **claims}
    assert says in (await by_oidc(client, idp, provider, 401, **who))["message"]


async def test_oidc_signature_and_one_use(client, admin, idp):
    provider = await save(client, admin, **oidc_body(idp))
    name = f"p-{tag()}"
    idp.sign_with = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    error = await by_oidc(client, idp, provider, 401, sub="s-1", preferred_username=name)
    assert "Signature verification failed" in error["message"]
    idp.sign_with = None

    idp.claims = {"sub": "s-1", "preferred_username": name}
    url, verifier = await start(client, provider)
    params = idp.approve(url)
    code = code_of(await client.get("/auth/sso/callback", params=params))
    # The same answer again, a made-up one, and none at all.
    for repeated in (params, {**params, "state": "x"}, {}):
        assert code_of(await client.get("/auth/sso/callback", params=repeated)) == "over"
    # Another browser gets nothing, and uses the code up.
    await finish(client, code, secrets.token_urlsafe(40), 401)
    await finish(client, code, verifier, 401)

    url, verifier = await start(client, provider)
    refusal = {"state": idp.approve(url)["state"], "error": "access_denied"}
    code = code_of(await client.get("/auth/sso/callback", params=refusal))
    assert "access_denied" in (await finish(client, code, verifier, 401))["message"]


async def test_mfa_and_the_end_of_a_session(client, admin, idp, monkeypatch):
    from src.core.config import get_settings

    monkeypatch.setattr(get_settings(), "mfa_required_roles", ["approver"])
    body = oidc_body(idp, default_role="approver", session_hours=1)
    provider = await save(client, admin, **body)
    who = {"sub": f"s-{tag()}", "preferred_username": f"m-{tag()}"}
    got = await by_oidc(client, idp, provider, **who)
    assert got["mfa_enrollment_required"]
    headers = {"Authorization": f"Bearer {got['access_token']}"}
    assert (await client.get("/notifications", headers=headers)).status_code == 403

    await save(client, admin, 200, provider["id"], **{**body, "mfa_done": True})
    got = await by_oidc(client, idp, provider, **who)
    assert not got["mfa_enrollment_required"]
    headers = {"Authorization": f"Bearer {got['access_token']}"}
    assert (await client.get("/notifications", headers=headers)).status_code == 200
    assert not (await client.get("/auth/mfa", headers=headers)).json()["data"]["required"]

    # New tokens keep both: the second factor and the hour at which it all ends.
    import jwt

    def claims(token):
        return jwt.decode(token, options={"verify_signature": False})

    fresh = await client.post("/auth/refresh", json={"refresh_token": got["refresh_token"]})
    first, second = claims(got["refresh_token"]), claims(fresh.json()["data"]["refresh_token"])
    assert first["end"] == second["end"] and second["mfa"] is True
    assert second["exp"] == first["end"] <= time.time() + 3600


async def test_an_existing_user_is_linked_only_when_allowed(client, admin, make_user, idp):
    name = f"loc-{tag()}"
    before = await client.get("/auth/me", headers=await make_user(name, "auditor"))
    body = oidc_body(idp)
    provider = await save(client, admin, **body)
    who = {"sub": f"s-{name}", "preferred_username": name}
    await by_oidc(client, idp, provider, 401, **who)
    await save(client, admin, 200, provider["id"], **{**body, "link_existing": True})
    user = await me(client, await by_oidc(client, idp, provider, **who))
    kept = ("id", "role", "auth_source")
    assert [user[k] for k in kept] == [before.json()["data"][k] for k in kept]


async def test_a_company_has_its_own_providers(client, admin, idp):
    code, boss = await add_company(client, admin)
    provider = await save(client, boss, **oidc_body(idp))
    assert (await client.get("/auth/sso")).json()["data"] == []
    assert (await client.get("/auth/sso?company=nobody")).json()["data"] == []
    listed = (await client.get("/auth/sso", params={"company": code})).json()["data"]
    assert [p["id"] for p in listed] == [provider["id"]]
    who = {"sub": "s-1", "preferred_username": f"c-{tag()}"}
    user = await me(client, await by_oidc(client, idp, provider, company=code, **who))
    assert user["company_code"] == code
    refused = {"challenge": "x" * 43, "company": None}
    resp = await client.post(f"/auth/sso/{provider['id']}/start", json=refused)
    assert resp.status_code == 404


async def test_ssh_with_a_one_time_password(client, admin, idp, gateway, lab):
    provider = await save(client, admin, **oidc_body(idp))
    name = f"ssh-{tag()}"
    tokens = await by_oidc(client, idp, provider, sub=name, preferred_username=name)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    async def password() -> str:
        resp = await client.post("/auth/gateway-password", headers=headers)
        assert resp.status_code == 200, resp.text
        return resp.json()["data"]["password"]

    async def signs_in(username: str, given: str) -> bool:
        try:
            conn = await asyncssh.connect(
                "127.0.0.1", gateway.port, username=f"{username}%nowhere", password=given,
                known_hosts=None, client_keys=None, agent_path=None, config=None,
                preferred_auth="password",
            )  # fmt: skip
        except asyncssh.PermissionDenied:
            return False
        conn.close()
        return True

    once = await password()
    assert await signs_in(name, once)
    assert not await signs_in(name, once)
    assert not await signs_in("admin", await password())  # nobody else's
    replaced, current = await password(), await password()
    assert not await signs_in(name, replaced)
    assert await signs_in(name, current)


# ── SAML ──


@pytest.mark.parametrize("sign", ["Assertion", "Response"])
async def test_saml_signs_in(client, admin, saml, sign):
    provider = await save(
        client, admin, **saml_body(saml, role_mappings=[{"group": "Audit", "role": "auditor"}])
    )
    name = f"sam-{tag()}"
    got = await by_saml(client, saml, provider, name=name, groups=["Audit"], sign=sign)
    user = await me(client, got)
    assert (user["username"], user["role"]) == (name, "auditor")
    assert user["email"] == f"{name}@example.com"


async def test_saml_answers_that_are_refused(client, admin, saml):
    provider = await save(client, admin, **saml_body(saml))
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def rename(root):
        root.find(".//{*}NameID").text = "admin"

    def wrap(root):
        """A made-up assertion beside the signed one."""
        signed = root.find("{*}Assertion")
        forged = copy.deepcopy(signed)
        forged.find(".//{*}NameID").text = "admin"
        root.insert(0, forged)

    def hide(root):
        """The signed one tucked away where nobody looks, a made-up one in its place."""
        signed = root.find("{*}Assertion")
        forged = copy.deepcopy(signed)
        forged.find(".//{*}NameID").text = "admin"
        forged.set("ID", "_evil")
        root.replace(signed, forged)
        forged.find("{*}Signature").append(signed)

    for how, says in (
        ({"sign": None}, "did not sign"),
        ({"key": other}, "signature is not from"),
        ({"change": rename}, "signature is not from"),
        ({"change": wrap}, "has no assertion"),
        ({"change": hide}, ""),
        ({"audience": "https://other.example"}, "is not for"),
        ({"recipient": "https://other.example/acs"}, "another sign-in"),
        ({"answers": "_someone"}, "another sign-in"),
        ({"ends": -600}, "not valid now"),
        ({"issuer": "https://evil.example"}, "another provider"),
    ):
        error = await by_saml(client, saml, provider, 401, **how)
        assert says in error["message"], (how, error)

    doctype = b'<!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>'
    url, verifier = await start(client, provider)
    form = {"RelayState": saml.asked(url)[1], "SAMLResponse": base64.b64encode(doctype).decode()}
    code = code_of(await client.post("/auth/sso/acs", data=form))
    assert "document type" in (await finish(client, code, verifier, 401))["message"]
    # Nobody asked for this one.
    assert code_of(await client.post("/auth/sso/acs", data={**form, "RelayState": "x"})) == "over"


async def test_saml_metadata(client, admin, saml):
    resp = await client.post(
        "/sso-providers/metadata", headers=admin, json={"xml": saml.metadata()}
    )
    got = resp.json()["data"]
    assert (got["issuer"], got["sign_in_url"]) == (saml.entity, saml.sign_in)
    assert got["certificates"].startswith("-----BEGIN CERTIFICATE-----")
    bad = {"xml": "<!DOCTYPE x><EntityDescriptor/>"}
    assert (
        await client.post("/sso-providers/metadata", headers=admin, json=bad)
    ).status_code == 422


# ── Administration ──


async def test_keeping_providers(client, admin, make_user, idp):
    body = oidc_body(idp)
    for wrong in (
        {"issuer": "http://idp.example"},
        {"console_url": "http://pamx.example"},
        {"console_url": f"{CONSOLE}/pamx"},
        {"client_id": None},
        {"client_secret": None},
        {"claim_username": ""},
        {"ca_pem": "nonsense"},
        {"role_mappings": [{"group": "x"}]},
    ):
        await save(client, admin, 422, **{**body, **wrong})
    provider = await save(client, admin, **body)
    await save(client, admin, 409, **body)
    tested = await client.post(f"/sso-providers/{provider['id']}/test", headers=admin)
    assert "publishes 1 keys" in tested.json()["data"]["message"]

    kept = {**body, "client_secret": None}
    await save(client, admin, 200, provider["id"], **{**kept, "name": "Renamed"})
    # The stored secret is not sent to a new address.
    elsewhere = {**kept, "issuer": "https://evil.example"}
    await save(client, admin, 422, provider["id"], **elsewhere)

    off = {**kept, "enabled": False}
    await save(client, admin, 200, provider["id"], **off)
    assert (await client.get("/auth/sso")).json()["data"] == []
    resp = await client.post(
        f"/auth/sso/{provider['id']}/start", json={"challenge": "x" * 43, "company": None}
    )
    assert resp.status_code == 404

    someone = await make_user(f"no-{tag()}")
    assert (await client.get("/sso-providers", headers=someone)).status_code == 403
    gone = await client.delete(f"/sso-providers/{provider['id']}", headers=admin)
    assert gone.status_code == 200
    # The local way in is always there.
    login = {"username": "admin", "password": ADMIN_PASSWORD}
    assert (await client.post("/auth/login", json=login)).status_code == 200


async def test_folders_shared_with_a_group(client, admin, idp):
    provider = await save(client, admin, **oidc_body(idp))
    safe = await new_safe(client, admin)
    who = {"sub": f"g-{tag()}", "preferred_username": f"g-{tag()}"}

    async def sees() -> bool:
        got = await by_oidc(client, idp, provider, **who, groups=["Ops Team"])
        headers = {"Authorization": f"Bearer {got['access_token']}"}
        listed = (await client.get("/safes", headers=headers)).json()["data"]
        return safe in [s["id"] for s in listed]

    assert not await sees()
    await grant(client, admin, safe, "group", "ops team", ["list"])
    assert await sees()
