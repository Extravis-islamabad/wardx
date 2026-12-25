"""Extra locks: credentials PAMX itself cannot open."""

from __future__ import annotations

import uuid

import pytest

from src.core.context import Actor
from src.core.enums import Role
from src.core.tenant import DEFAULT_TENANT
from src.dependencies.access import build_checkout_service
from src.dependencies.vault import build_vault_service
from src.errors.exceptions import ConflictError
from src.repositories.rotation.rotation_job_repository import RotationJobRepository
from src.services.inventory.account_service import ACCOUNT_SECRET
from src.services.vault.vault_service import ExtraLocked
from src.vault import extra_lock
from src.vault.envelope import VaultIntegrityError
from tests.integration.approvals_support import person, run_sql
from tests.integration.provider.provider_support import (
    DEVICE_PASSWORD,
    caller,
    create_app,
    fetch,
    fetchable,
    token,
)
from tests.integration.safes_support import ALL_PERMS, SECRET, grant, new_account, new_safe, tag
from tests.integration.test_break_glass import make_holder

pytestmark = pytest.mark.asyncio(loop_scope="session")

FIRST, SECOND, NEW = "first lock password", "second lock password", "another lock password"


def test_what_a_lock_is_made_of():
    private, public = extra_lock.new_pair()
    other, _ = extra_lock.new_pair()
    sealed = extra_lock.lock_text(public, "Pa$$ wörd", b"account-1")
    assert extra_lock.is_locked(sealed) and "Pa$$" not in sealed
    assert sealed != extra_lock.lock_text(public, "Pa$$ wörd", b"account-1")
    assert extra_lock.unlock_text(private, sealed, b"account-1") == "Pa$$ wörd"
    for key, about in ((other, b"account-1"), (private, b"account-2")):
        with pytest.raises(VaultIntegrityError):
            extra_lock.unlock_text(key, sealed, about)
    with pytest.raises(VaultIntegrityError):
        extra_lock.open_with(private, b"short", b"account-1")
    kept = extra_lock.seal_with_password(FIRST, private, b"me")
    assert extra_lock.open_with_password(FIRST, kept, b"me") == private
    with pytest.raises(VaultIntegrityError):
        extra_lock.open_with_password(SECOND, kept, b"me")


@pytest.fixture
async def vault(client, admin, make_user):
    """A folder with two keepers who have lock passwords, a credential and a lock of the first."""
    safe = await new_safe(client, admin)
    one, two, none = [
        await person(client, make_user, admin, safe, ALL_PERMS, role="admin") for _ in range(3)
    ]
    for who, password in ((one, FIRST), (two, SECOND)):
        resp = await client.put("/lock-password", headers=who["headers"], json={"new": password})
        assert resp.status_code == 200, resp.text
    account = await new_account(client, one["headers"], safe)
    lock = await client.post(
        "/extra-locks", headers=one["headers"], json={"name": f"lock-{tag()}", "password": FIRST}
    )
    assert lock.status_code == 201, lock.text
    return {
        "one": one,
        "two": two,
        "none": none,
        "account": account["id"],
        "lock": lock.json()["data"]["id"],
    }


async def put_on(client, v, expect=200, who="one", password=FIRST):
    resp = await client.put(
        f"/accounts/{v['account']}/extra-lock",
        headers=v[who]["headers"],
        json={"lock_id": v["lock"], "password": password},
    )
    assert resp.status_code == expect, resp.text
    return resp.json()


async def reveal(client, v, who: str, password: str | None):
    headers = v[who]["headers"]
    taken = await client.post(
        "/checkouts", headers=headers, json={"account_id": v["account"], "reason": "a look"}
    )
    assert taken.status_code == 201, taken.text
    checkout = taken.json()["data"]["id"]
    resp = await client.post(
        f"/checkouts/{checkout}/reveal", headers=headers, json={"lock_password": password}
    )
    await client.post(f"/checkouts/{checkout}/checkin", headers=headers)
    return resp


async def test_only_its_people_open_it_with_their_password(client, admin, vault):
    changed = await put_on(client, vault)
    assert changed["data"]["extra_lock"].startswith("lock-")

    opened = await reveal(client, vault, "one", FIRST)
    assert opened.json()["data"]["value"] == SECRET
    for who, password, status, code in (
        ("one", None, 409, "extra_lock_password"),
        ("one", "a wrong password", 403, "wrong_lock_password"),
        ("two", SECOND, 403, "forbidden"),  # an administrator with every right on the folder
        ("none", "whatever it is", 403, "forbidden"),
    ):
        refused = await reveal(client, vault, who, password)
        assert (refused.status_code, refused.json()["error"]["code"]) == (status, code)

    # Let in by a member, and by nobody else.
    path = f"/extra-locks/{vault['lock']}/members"
    second = vault["two"]["user"]["id"]
    body = {"user_id": second, "password": SECOND}
    assert (await client.post(path, headers=vault["two"]["headers"], json=body)).status_code == 403
    body["password"] = FIRST
    first = vault["one"]["headers"]
    assert (await client.post(path, headers=first, json=body)).status_code == 200
    assert (await reveal(client, vault, "two", SECOND)).json()["data"]["value"] == SECRET
    # Somebody without a lock password has nothing to be let in with.
    body["user_id"] = vault["none"]["user"]["id"]
    assert (await client.post(path, headers=first, json=body)).status_code == 409
    people = (await client.get("/extra-locks/people", headers=admin)).json()["data"]
    assert second in {p["id"] for p in people}
    assert vault["none"]["user"]["id"] not in {p["id"] for p in people}

    assert (await client.delete(f"{path}/{second}", headers=first)).status_code == 200
    assert (await reveal(client, vault, "two", SECOND)).status_code == 403
    last = await client.delete(f"{path}/{vault['one']['user']['id']}", headers=first)
    assert last.status_code == 409


async def test_pamx_itself_cannot_use_it(client, admin, vault):
    account = uuid.UUID(vault["account"])
    headers = vault["one"]["headers"]
    await client.put(
        f"/accounts/{account}/secret", headers=headers, json={"value": "An-Older-One-1"}
    )
    changed = await put_on(client, vault)
    async with DEFAULT_TENANT.session_factory()() as session:
        store = build_vault_service(session)
        version = changed["data"]["secret_version"]
        about = {"owner_type": ACCOUNT_SECRET, "owner_id": account}
        with pytest.raises(ExtraLocked):
            await store.read(**about, version=version)
        # Nothing readable is left behind.
        assert list(await store.labels(ACCOUNT_SECRET, account)) == [version]
        with pytest.raises(ConflictError):
            await RotationJobRepository(session).create({"account_id": account})
    interval = await client.patch(
        f"/accounts/{account}", headers=headers, json={"rotation_interval_days": 30}
    )
    assert interval.status_code == 409
    kept = await client.post(
        f"/accounts/{account}/files", headers=headers, params={"name": "a.txt"}, content=b"x"
    )
    assert kept.status_code == 409, kept.text


async def test_a_new_password_is_stored_without_a_lock_password_and_stays_locked(client, vault):
    await put_on(client, vault)
    stored = await client.put(
        f"/accounts/{vault['account']}/secret",
        headers=vault["none"]["headers"],
        json={"value": "Changed-By-Hand-2"},
    )
    assert stored.status_code == 200
    assert (await reveal(client, vault, "none", "x")).status_code == 403
    opened = await reveal(client, vault, "one", FIRST)
    assert opened.json()["data"]["value"] == "Changed-By-Hand-2"


async def test_taking_it_off(client, vault):
    await put_on(client, vault)
    path = f"/accounts/{vault['account']}/extra-lock/remove"
    other = vault["none"]["headers"]
    assert (await client.post(path, headers=other, json={"password": "x"})).status_code == 403
    gone = await client.delete(f"/extra-locks/{vault['lock']}", headers=other)
    assert gone.status_code == 409  # a credential is under it
    mine = await client.post(path, headers=vault["one"]["headers"], json={"password": FIRST})
    assert mine.json()["data"]["extra_lock"] is None
    assert (await reveal(client, vault, "none", None)).json()["data"]["value"] == SECRET

    # Without the lock password, only together with the stored password.
    await put_on(client, vault)
    thrown = await client.post(path, headers=other, json={"discard": True})
    data = thrown.json()["data"]
    assert data["extra_lock"] is None and data["has_secret"] is False
    assert (await client.delete(f"/extra-locks/{vault['lock']}", headers=other)).status_code == 200


async def test_the_lock_password(client, vault):
    headers = vault["one"]["headers"]
    await put_on(client, vault)
    wrong = await client.put("/lock-password", headers=headers, json={"new": NEW})
    assert wrong.json()["error"]["code"] == "extra_lock_password"
    short = await client.put("/lock-password", headers=headers, json={"new": "short"})
    assert short.status_code == 422
    changed = await client.put(
        "/lock-password", headers=headers, json={"new": NEW, "current": FIRST}
    )
    assert changed.status_code == 200, changed.text
    assert (await reveal(client, vault, "one", NEW)).json()["data"]["value"] == SECRET

    # Forgotten by the only one who could: refused while something would be lost.
    assert (await client.delete("/lock-password", headers=headers)).status_code == 409
    for _ in range(5):
        assert (await reveal(client, vault, "one", FIRST)).status_code == 403
    paused = await reveal(client, vault, "one", NEW)
    assert paused.json()["error"]["code"] == "lock_paused"
    await run_sql("UPDATE vault.lock_keys SET locked_until = now() - interval '1 minute'")
    assert (await reveal(client, vault, "one", NEW)).status_code == 200

    # With a second one, the first can start again and be let in anew.
    path = f"/extra-locks/{vault['lock']}/members"
    second = {"user_id": vault["two"]["user"]["id"], "password": NEW}
    assert (await client.post(path, headers=headers, json=second)).status_code == 200
    assert (await client.delete("/lock-password", headers=headers)).status_code == 200
    present = await client.get("/lock-password", headers=headers)
    assert present.json()["data"] == {"present": False}
    assert (await reveal(client, vault, "one", NEW)).status_code == 403
    await client.put("/lock-password", headers=headers, json={"new": FIRST})
    back = {"user_id": vault["one"]["user"]["id"], "password": SECOND}
    await client.post(path, headers=vault["two"]["headers"], json=back)
    assert (await reveal(client, vault, "one", FIRST)).json()["data"]["value"] == SECRET


async def test_what_cannot_be_locked(client, admin, vault):
    headers = vault["one"]["headers"]
    await put_on(client, vault, expect=403, password="not my lock password")  # noqa: S106
    await put_on(client, vault, expect=403, who="two", password=SECOND)
    file = await client.post(
        f"/accounts/{vault['account']}/files",
        headers=headers,
        params={"name": "a.txt"},
        content=b"x",
    )
    assert file.status_code == 201, file.text
    await put_on(client, vault, expect=409)


async def test_neither_applications_nor_emergency_access_nor_sessions(
    app, client, admin, make_user, vault
):
    created = await create_app(client, admin)
    safe, target, account = await fetchable(client, admin, created)
    one = vault["one"]
    await grant(client, admin, safe, "user", one["user"]["id"], ALL_PERMS)
    locked = {**vault, "account": account["id"]}
    async with caller(app, created.ip) as c:
        headers = await token(c, created)
        before = await fetch(c, headers, external_ref=target["external_ref"])
        assert before.status_code == 200, before.text
        await put_on(client, locked)
        after = await fetch(c, headers, external_ref=target["external_ref"])
        assert after.status_code >= 400 and DEVICE_PASSWORD not in after.text

    holder = await make_holder(client, admin, make_user)
    broken = await client.post(
        f"/accounts/{account['id']}/emergency-reveal",
        headers=holder["headers"],
        json={"reason": "Everything else is down"},
    )
    assert broken.status_code == 409 and "extra lock" in broken.json()["error"]["message"]

    actor = Actor(id=uuid.UUID(one["user"]["id"]), username="one", role=Role.ADMIN)
    async with DEFAULT_TENANT.session_factory()() as session:
        with pytest.raises(ConflictError, match="extra lock"):
            await build_checkout_service(session).checkout(
                actor, account_id=uuid.UUID(account["id"]), reason="a session", for_session=True
            )
