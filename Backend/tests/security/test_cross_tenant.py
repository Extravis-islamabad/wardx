"""Cross-tenant isolation: tenant A's credentials never reach tenant B's data.

Contract, for every tenant-scoped resource (targets, accounts, secrets, requests,
check-outs, sessions, recordings, command rules, audit events, users, directory):
- A's token with B's real ids reads as 404, the same as an id that does not exist
  (no existence oracle), for GET, PATCH, PUT, DELETE and action POSTs.
- A's lists never contain B's rows, whatever the filters.
- Pointing ``X-Active-Tenant-Id`` at B is 403, and is audited.
- A secret sealed for B cannot be opened with A's tenant key (AAD and key both differ).
"""

from __future__ import annotations

import pytest

from tests.integration.tenant_support import (
    PASSWORD,
    build_company,
    open_own_secret,
    scalar,
    sealed_secret,
    sign_in,
)


@pytest.fixture(scope="module")
async def two_tenants(client, admin):
    return await build_company(client, admin), await build_company(client, admin)


RESOURCES = [
    ("GET", "/targets/{target_id}"),
    ("PATCH", "/targets/{target_id}"),
    ("DELETE", "/targets/{target_id}"),
    ("GET", "/accounts/{account_id}"),
    ("PUT", "/accounts/{account_id}/secret"),
    ("PUT", "/accounts/{account_id}/extra-lock"),
    ("POST", "/accounts/{account_id}/extra-lock/remove"),
    ("POST", "/checkouts/{checkout_id}/reveal"),
    ("POST", "/checkouts/{checkout_id}/checkin"),
    ("POST", "/requests/{request_id}/decision"),
    ("GET", "/sessions/{session_id}"),
    ("GET", "/sessions/{session_id}/recording"),
    ("POST", "/sessions/{session_id}/terminate"),
]

BODIES = {
    "/accounts/{account_id}/extra-lock": {
        "lock_id": "00000000-0000-0000-0000-000000000001",
        "password": "whatever it is",
    },
    "/accounts/{account_id}/extra-lock/remove": {"discard": True},
    "/accounts/{account_id}/secret": {"secret": "Another-Secret-1"},
    "/requests/{request_id}/decision": {"approve": True},
    "/sessions/{session_id}/terminate": {"reason": "not yours"},
}


@pytest.mark.parametrize(("method", "path"), RESOURCES)
async def test_tenant_a_cannot_touch_tenant_b_by_id(two_tenants, method, path):
    a, b = two_tenants
    body = BODIES.get(path, {})
    resp = await a.client.request(method, path.format(**b.ids), headers=a.admin, json=body)
    assert resp.status_code == 404, resp.text


@pytest.mark.parametrize("path", [p for m, p in RESOURCES if m == "GET" and "recording" not in p])
async def test_the_same_ids_work_in_their_own_company(two_tenants, path):
    """Guards the guard: a wrong path would be a 404 for everybody."""
    _, b = two_tenants
    assert (await b.client.get(path.format(**b.ids), headers=b.admin)).status_code == 200


async def test_the_default_company_cannot_touch_the_others(two_tenants, client, admin):
    _, b = two_tenants
    for method, path in RESOURCES:
        body = BODIES.get(path, {})
        resp = await client.request(method, path.format(**b.ids), headers=admin, json=body)
        assert resp.status_code == 404, (path, resp.text)


async def test_tenant_a_lists_never_include_tenant_b_rows(two_tenants):
    a, b = two_tenants
    for path in ("/targets", "/accounts", "/checkouts", "/sessions", "/audit/events", "/users"):
        rows = (await a.client.get(path, headers=a.admin, params={"page_size": 200})).json()["data"]
        assert not {r["id"] for r in rows} & b.all_ids


async def test_active_tenant_header_cannot_switch_tenant(two_tenants):
    a, b = two_tenants
    headers = {**a.admin, "X-Active-Tenant-Id": b.tenant_id}
    assert (await a.client.get("/targets", headers=headers)).status_code == 403


async def test_secret_sealed_for_b_cannot_be_opened_with_a_key(two_tenants):
    a, b = two_tenants
    account = b.ids["account_id"]
    stolen = await sealed_secret(b, account)
    assert await open_own_secret(b, account) == b.secret
    with pytest.raises(Exception, match="failed authentication"):
        await open_own_secret(a, account, stolen)


async def test_a_company_database_holds_no_keys(two_tenants):
    for company in two_tenants:
        assert await scalar(company.context, "SELECT count(*) FROM keystore.tenant_keys") == 0


async def test_switching_company_is_refused_and_audited(two_tenants):
    a, b = two_tenants
    await a.client.get("/targets", headers={**a.admin, "X-Active-Tenant-Id": b.tenant_id})
    events = (
        await a.client.get("/audit/events", headers=a.admin, params={"action": "access.denied"})
    ).json()["data"]
    assert events
    seen_by_b = (
        await b.client.get("/audit/events", headers=b.admin, params={"action": "access.denied"})
    ).json()["data"]
    assert seen_by_b == []


async def test_same_user_name_is_another_person_in_each_company(two_tenants):
    a, b = two_tenants
    for company in two_tenants:
        me = (await company.client.get("/auth/me", headers=company.admin)).json()["data"]
        assert me["username"] == "admin" and me["id"] == company.ids["user_id"]
        assert me["company_code"] == company.code
    # The companies' admin password is not the default company's.
    assert (await sign_in(a.client, "admin", PASSWORD)).status_code == 401
    assert a.ids["user_id"] != b.ids["user_id"]


async def test_an_unknown_company_answers_like_a_wrong_password(two_tenants):
    a, _ = two_tenants
    unknown = await sign_in(a.client, "admin", PASSWORD, "no-such-company")
    wrong = await sign_in(a.client, "admin", "Wrong-Passw0rd-1", a.code)
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json() == wrong.json()


async def test_company_admins_hold_no_platform_permission(two_tenants):
    a, _ = two_tenants
    me = (await a.client.get("/auth/me", headers=a.admin)).json()["data"]
    assert not {"tenants.manage", "cluster.view"} & set(me["permissions"])
    assert (await a.client.get("/tenants", headers=a.admin)).status_code == 403
    assert (await a.client.get("/health/cluster", headers=a.admin)).status_code == 403
    new = {"code": "sneaky", "name": "Sneaky", "admin_username": "adm", "admin_password": PASSWORD}
    assert (await a.client.post("/tenants", headers=a.admin, json=new)).status_code == 403


async def test_each_company_has_an_audit_chain_of_its_own(two_tenants, client, admin):
    for who, h in [(client, admin)] + [(c.client, c.admin) for c in two_tenants]:
        assert (await who.post("/audit/verify", headers=h)).json()["data"]["ok"] is True
    a, b = two_tenants
    rows = (await a.client.get("/audit/events", headers=a.admin, params={"page_size": 200})).json()
    assert not {r["actor_id"] for r in rows["data"]} & {b.ids["user_id"]}


async def test_an_application_belongs_to_one_company(two_tenants):
    a, b = two_tenants
    created = await b.client.post(
        "/apps", headers=b.admin, json={"name": "collector", "ip_allowlist": ["127.0.0.0/8"]}
    )
    assert created.status_code == 201, created.text
    app = created.json()["data"]
    secret = app["client_secret"]

    async def token(client_id):
        return await a.client.post(
            "/provider/token", json={"client_id": client_id, "client_secret": secret}
        )

    assert (await token(f"{b.code}/{app['client_id']}")).status_code == 200
    assert (await token(f"{a.code}/{app['client_id']}")).status_code == 401
    assert (await token(app["client_id"])).status_code == 401


async def test_the_gateway_signs_people_in_to_their_own_company(two_tenants):
    from src.core.config import get_settings
    from src.errors.exceptions import AppError
    from src.gateway.broker import Broker, GatewayDenied

    a, b = two_tenants
    broker = Broker(get_settings(), "test", a.context)
    actor = await broker.authenticate("admin", PASSWORD, "127.0.0.1")
    assert str(actor.id) == a.ids["user_id"]
    target = (await b.client.get(f"/targets/{b.ids['target_id']}", headers=b.admin)).json()["data"]
    with pytest.raises(GatewayDenied, match="No active asset"):
        await broker.open(
            actor, target_name=target["name"], account_username="root", mode="shell", command=None
        )
    with pytest.raises(AppError):
        await Broker(get_settings(), "test").authenticate("admin", PASSWORD, "127.0.0.1")


async def test_suspending_a_company_ends_every_way_in(client, admin):
    c = await build_company(client, admin)
    refresh = (await sign_in(client, "admin", PASSWORD, c.code)).json()["data"]["refresh_token"]
    resp = await client.patch(f"/tenants/{c.tenant_id}", headers=admin, json={"suspended": True})
    assert resp.json()["data"]["state"] == "suspended"
    assert (await client.get("/targets", headers=c.admin)).status_code == 401
    again = await client.post("/auth/refresh", json={"refresh_token": refresh})
    assert again.status_code == 401
    assert (await sign_in(client, "admin", PASSWORD, c.code)).status_code == 401
    await client.patch(f"/tenants/{c.tenant_id}", headers=admin, json={"suspended": False})
    assert (await client.get("/targets", headers=c.admin)).status_code == 200
    main = "00000000-0000-0000-0000-000000000001"
    refused = await client.patch(f"/tenants/{main}", headers=admin, json={"suspended": True})
    assert refused.status_code == 409


async def test_background_jobs_run_in_every_company(two_tenants):
    from src.scheduler.jobs import every_tenant, expiry_sweep

    for company in two_tenants:
        async with company.context.session_factory()() as session:
            from sqlalchemy import text

            await session.execute(
                text("UPDATE access.checkouts SET expires_at = NOW() - INTERVAL '1 minute'")
            )
            await session.commit()
    await every_tenant(expiry_sweep)()
    for company in two_tenants:
        sql = "SELECT count(*) FROM access.checkouts WHERE status = 'active'"
        assert await scalar(company.context, sql) == 0


async def test_a_code_is_used_once(two_tenants, client, admin):
    a, _ = two_tenants
    body = {"name": "Again", "admin_username": "admin", "admin_password": PASSWORD}
    resp = await client.post("/tenants", headers=admin, json={**body, "code": a.code})
    assert resp.status_code == 409
    for bad in ("a", "Has Space", "-dash", "semi;colon", 'quo"te'):
        resp = await client.post("/tenants", headers=admin, json={**body, "code": bad})
        assert resp.status_code == 422, bad
