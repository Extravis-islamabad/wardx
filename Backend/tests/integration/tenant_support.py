"""Two companies with a target, an account, a check-out, a request and a session each."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field

from httpx import AsyncClient
from sqlalchemy import text

from src.core.tenant import TenantContext, tenant_scope
from src.repositories.vault.secret_repository import SecretRepository
from src.services.platform.tenant_registry import registry
from tests.integration.safes_support import ALL_PERMS, checkout, grant, me, new_account, new_safe

PASSWORD = "Company-Passw0rd-1"


@dataclass
class Company:
    client: AsyncClient
    code: str
    tenant_id: str
    context: TenantContext
    admin: dict[str, str]
    secret: str
    ids: dict[str, str] = field(default_factory=dict)

    @property
    def all_ids(self) -> set[str]:
        return set(self.ids.values())


async def sign_in(client: AsyncClient, username: str, password: str, company: str | None = None):
    return await client.post(
        "/auth/login", json={"username": username, "password": password, "company": company}
    )


async def headers(client: AsyncClient, username: str, password: str, company: str) -> dict:
    resp = await sign_in(client, username, password, company)
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['data']['access_token']}"}


async def add_company(client: AsyncClient, platform_admin: dict) -> tuple[str, dict]:
    """(code, the first administrator's headers)."""
    code = f"co-{uuid.uuid4().hex[:8]}"
    resp = await client.post(
        "/tenants",
        headers=platform_admin,
        json={
            "code": code,
            "name": f"Company {code}",
            "admin_username": "admin",
            "admin_password": PASSWORD,
        },
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["data"]["state"] == "active"
    return code, await headers(client, "admin", PASSWORD, code)


async def build_company(client: AsyncClient, platform_admin: dict) -> Company:
    code, admin = await add_company(client, platform_admin)
    tenant = await registry.by_code(code)
    c = Company(client, code, str(tenant.id), tenant.context(), admin, f"secret-{code}")
    # Members are added by a second administrator: nobody grants to themselves.
    second = {"username": "second", "password": PASSWORD, "role": "admin"}
    assert (await client.post("/users", headers=admin, json=second)).status_code == 201
    other = await headers(client, "second", PASSWORD, code)
    user_id = (await me(client, admin))["id"]
    open_safe, approval_safe = await new_safe(client, admin), await new_safe(client, admin)
    for safe in (open_safe, approval_safe):
        await grant(client, other, safe, "user", user_id, ALL_PERMS)
    policy = await client.put(
        f"/safes/{approval_safe}/policy",
        headers=admin,
        json={"approval_required": True, "levels": [{}]},
    )
    assert policy.status_code == 200, policy.text
    account = await new_account(client, admin, open_safe, secret=c.secret)
    guarded = await new_account(client, admin, approval_safe)
    request = await client.post(
        "/requests",
        headers=admin,
        json={"account_id": guarded["id"], "reason": "two companies", "duration_minutes": 5},
    )
    assert request.status_code == 201, request.text
    out = await checkout(client, admin, account["id"])
    assert out.status_code == 201, out.text
    c.ids = {
        "user_id": user_id,
        "safe_id": open_safe,
        "account_id": account["id"],
        "target_id": account["target"]["id"],
        "checkout_id": out.json()["data"]["id"],
        "request_id": request.json()["data"]["id"],
    }
    async with c.context.session_factory()() as session:
        c.ids["session_id"] = str(
            await session.scalar(
                text(
                    "INSERT INTO access.sessions (user_id, account_id, target_id, checkout_id, "
                    "account_username, target_name, target_address, protocol, status) "
                    "VALUES (:u, :a, :t, :c, 'root', 'x', '10.0.0.1', 'ssh', 'active') "
                    "RETURNING id"
                ),
                {
                    "u": user_id,
                    "a": account["id"],
                    "t": account["target"]["id"],
                    "c": c.ids["checkout_id"],
                },
            )
        )
        await session.commit()
    return c


async def open_own_secret(company: Company, account_id: str, sealed=None) -> str:
    """Open a sealed secret with this company's keys, wherever the blob came from."""
    from src.dependencies.vault import build_vault_service
    from src.vault.envelope import open_sealed, secret_aad

    with tenant_scope(company.context):
        async with company.context.session_factory()() as session:
            vault = build_vault_service(session)
            sealed = sealed or await sealed_secret(company, account_id)
            aad = secret_aad("account", uuid.UUID(account_id), 1)
            return (await open_sealed(vault._provider, sealed, aad)).decode()


async def sealed_secret(company: Company, account_id: str):
    async with company.context.session_factory()() as session:
        return await SecretRepository(session).get("account", uuid.UUID(account_id), 1)


async def scalar(context: TenantContext, sql: str, **params):
    async with context.session_factory()() as session:
        return await session.scalar(text(sql), params)
