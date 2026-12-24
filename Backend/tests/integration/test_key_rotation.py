"""New key versions, and moving secrets to them while everything stays readable."""

from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import text

from src.core.tenant import current_tenant
from src.dependencies.key_rotation import build_key_rotation_service, rewrap_keys
from src.dependencies.vault import build_vault_service
from src.keys.file_provider import FileKeyProvider
from src.keys.runtime import key_provider, set_key_provider
from src.services.keys import tenant_key_service
from src.vault.envelope import seal, secret_aad
from tests.integration.tenant_support import add_company

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def _store(plaintext: str) -> uuid.UUID:
    owner = uuid.uuid4()
    async with current_tenant().session_factory()() as session:
        await build_vault_service(session).store(
            owner_type="test", owner_id=owner, version=1, plaintext=plaintext, created_by=None
        )
        await session.commit()
    return owner


async def _store_as_before(plaintext: str) -> uuid.UUID:
    """Under the master key directly, as the main company did."""
    owner = uuid.uuid4()
    sealed = await seal(key_provider(), plaintext.encode(), secret_aad("test", owner, 1))
    async with current_tenant().session_factory()() as session:
        await build_vault_service(session)._repo.add(
            owner_type="test", owner_id=owner, version=1, sealed=sealed, created_by=None
        )
        await session.commit()
    return owner


async def _read(owner: uuid.UUID) -> str:
    tenant_key_service.clear_cache()
    async with current_tenant().session_factory()() as session:
        return await build_vault_service(session).read(owner_type="test", owner_id=owner, version=1)


async def _row(owner: uuid.UUID):
    async with current_tenant().session_factory()() as session:
        return (
            await session.execute(
                text("SELECT kek_id, ciphertext FROM vault.secrets WHERE owner_id = :o"),
                {"o": owner},
            )
        ).one()


async def _keys(client, headers) -> dict[str, dict]:
    resp = await client.get("/keys", headers=headers)
    assert resp.status_code == 200, resp.text
    return {k["purpose"]: k for k in resp.json()["data"]}


async def _chain_is_whole(client, headers) -> None:
    check = (await client.post("/audit/verify", headers=headers)).json()["data"]
    assert check["ok"], check


async def test_the_main_company_leaves_the_master_key(client, admin):
    old = await _store_as_before("from before")
    new = await _store("from now")
    assert (await _row(old)).kek_id == key_provider().active_key_id
    assert (await _row(new)).kek_id.startswith("tenant-vault-v")
    assert await _read(old) == "from before"
    assert (await _keys(client, admin))["vault"]["waiting"] >= 1

    before = await _row(old)
    await rewrap_keys()
    after = await _row(old)
    assert after.kek_id == (await _row(new)).kek_id and after.ciphertext == before.ciphertext
    assert (await _read(old), await _read(new)) == ("from before", "from now")
    assert (await _keys(client, admin))["vault"]["waiting"] == 0
    await _chain_is_whole(client, admin)


async def test_a_new_vault_key_takes_over(client, admin):
    owner = await _store("moves along")
    version = (await _keys(client, admin))["vault"]["version"]
    resp = await client.post("/keys/vault/rotate", headers=admin)
    assert resp.status_code == 200, resp.text
    vault = next(k for k in resp.json()["data"] if k["purpose"] == "vault")
    assert vault["version"] == version + 1 and vault["waiting"] >= 1
    assert await _read(owner) == "moves along"
    await rewrap_keys()
    assert (await _row(owner)).kek_id == f"tenant-vault-v{version + 1}"
    assert await _read(owner) == "moves along"
    events = await client.get("/audit/events", headers=admin, params={"action": "keys.rotate"})
    assert events.json()["data"][0]["details"]["to_version"] == version + 1


async def test_the_audit_chain_goes_on_under_a_new_key(client, admin):
    for purpose in ("audit", "files"):
        resp = await client.post(f"/keys/{purpose}/rotate", headers=admin)
        assert resp.status_code == 200, resp.text
    await _store("after")
    await client.post("/keys/audit/rotate", headers=admin)
    tenant_key_service.clear_cache()
    await _chain_is_whole(client, admin)


async def test_a_new_master_key_takes_over_every_companys_keys(client, admin):
    owner, old = await _store("safe"), await _store_as_before("safe too")
    await add_company(client, admin)
    before = key_provider()
    raw = before._keys[before.active_key_id]
    after = FileKeyProvider(os.urandom(32), [raw])
    try:
        set_key_provider(after)
        assert (await _keys(client, admin))["vault"]["master_waiting"] >= 1
        await rewrap_keys()
        assert all(k["master_waiting"] == 0 for k in (await _keys(client, admin)).values())
        # The old one is no longer needed for anything.
        set_key_provider(FileKeyProvider(after._keys[after.active_key_id]))
        assert (await _read(owner), await _read(old)) == ("safe", "safe too")
        async with current_tenant().session_factory()() as session:
            left = await session.scalar(
                text("SELECT count(*) FROM keystore.tenant_keys WHERE kek_id <> :k"),
                {"k": after.active_key_id},
            )
        assert left == 0
        await _chain_is_whole(client, admin)
    finally:
        # Other tests go on under the first master key.
        set_key_provider(FileKeyProvider(raw, [after._keys[after.active_key_id]]))
        await rewrap_keys()
        set_key_provider(before)
        tenant_key_service.clear_cache()
    assert await _read(owner) == "safe"


async def test_a_damaged_secret_does_not_hold_up_the_others(client, admin):
    bad, good = await _store("bad"), await _store("good")
    async with current_tenant().session_factory()() as session:
        await session.execute(
            text("UPDATE vault.secrets SET wrapped_dek = :w WHERE owner_id = :o"),
            {"w": os.urandom(48), "o": bad},
        )
        await session.commit()
    await client.post("/keys/vault/rotate", headers=admin)
    async with current_tenant().session_factory()() as session:
        moved, failed = await build_key_rotation_service(session).rewrap()
    assert failed == 1 and moved >= 1
    assert await _read(good) == "good"
    assert (await _keys(client, admin))["vault"]["waiting"] == 1
    async with current_tenant().session_factory()() as session:
        await session.execute(text("DELETE FROM vault.secrets WHERE owner_id = :o"), {"o": bad})
        await session.commit()


async def test_only_administrators_and_only_their_companys_keys(client, admin, make_user):
    someone = await make_user(f"keys-{uuid.uuid4().hex[:6]}")
    assert (await client.get("/keys", headers=someone)).status_code == 403
    assert (await client.post("/keys/vault/rotate", headers=someone)).status_code == 403
    assert (await client.post("/keys/identity/rotate", headers=admin)).status_code == 422

    _, theirs = await add_company(client, admin)
    mine = (await _keys(client, admin))["vault"]["version"]
    resp = await client.post("/keys/vault/rotate", headers=theirs)
    assert resp.status_code == 200, resp.text
    assert (await _keys(client, theirs))["vault"]["version"] == 2
    assert (await _keys(client, admin))["vault"]["version"] == mine
