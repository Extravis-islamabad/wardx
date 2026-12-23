"""Secret templates: the fields of an account, who sees them, and what may change."""

from __future__ import annotations

import json

import pytest

from tests.integration.safes_support import (
    ALL_PERMS,
    checkout,
    grant,
    me,
    new_account,
    new_safe,
    tag,
)

ENABLE = "Enable-Secret-77"  # gitleaks:allow
FIELDS = [
    {"label": "Enable password", "secret": True},
    {"label": "Site"},
    {"label": "Port", "kind": "number"},
    {"label": "Env", "kind": "choice", "options": ["Prod", "Test"]},
    {"label": "Console", "kind": "url"},
]


async def _template(client, admin, fields=FIELDS, **extra) -> dict:
    resp = await client.post(
        "/templates", headers=admin, json={"name": f"tpl {tag()}", "fields": fields, **extra}
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["data"]


@pytest.fixture
async def owner(make_user) -> dict:
    """An administrator who, unlike ``admin``, is a member of ``safe``."""
    return await make_user(f"keeper{tag()}", role="admin")


@pytest.fixture
async def safe(client, admin, owner) -> str:
    safe_id = await new_safe(client, admin)
    await grant(client, admin, safe_id, "user", (await me(client, owner))["id"], ALL_PERMS)
    return safe_id


async def _set(client, owner, account_id, template_id, **fields):
    return await client.put(
        f"/accounts/{account_id}/fields",
        headers=owner,
        json={"template_id": template_id, "fields": fields},
    )


def _values(account: dict) -> dict:
    return {f["key"]: f["value"] for f in account["fields"] if f["filled"]}


async def test_starting_templates_exist(client, owner):
    names = {t["name"] for t in (await client.get("/templates", headers=owner)).json()["data"]}
    assert {"Network device login", "Database account", "SSH key"} <= names


async def test_a_secret_field_leaves_only_with_the_secret(client, owner, safe):
    tpl = await _template(client, owner)
    account = await new_account(
        client,
        owner,
        safe,
        template_id=tpl["id"],
        fields={"enable_password": ENABLE, "site": "Lahore"},
    )
    assert _values(account) == {"enable_password": None, "site": "Lahore"}
    for path in (f"/accounts/{account['id']}", f"/accounts?safe_id={safe}"):
        assert ENABLE not in (await client.get(path, headers=owner)).text

    held = (await checkout(client, owner, account["id"])).json()["data"]
    shown = await client.post(f"/checkouts/{held['id']}/reveal", headers=owner)
    assert shown.json()["data"]["fields"] == [
        {"key": "enable_password", "label": "Enable password", "value": ENABLE}
    ]
    # The trail names the field and never its value.
    events = await client.get("/audit/events?page_size=100", headers=owner)
    assert ENABLE not in events.text
    reveal = next(e for e in events.json()["data"] if e["action"] == "secret.reveal")
    assert reveal["details"]["fields"] == ["enable_password"]


async def test_the_database_holds_no_secret_field_in_clear(client, owner, safe):
    from sqlalchemy import text

    from src.core.tenant import current_tenant

    tpl = await _template(client, owner)
    account = await new_account(
        client, owner, safe, template_id=tpl["id"], fields={"enable_password": ENABLE}
    )
    async with current_tenant().session_factory()() as session:
        row = await session.scalar(
            text("SELECT row_to_json(a)::text FROM inventory.accounts a WHERE id = :id"),
            {"id": account["id"]},
        )
        sealed = text(
            "SELECT count(*) FROM vault.secrets WHERE owner_type='account_fields'"
            " AND owner_id = :id"
        )
        assert ENABLE not in row and json.loads(row)["secret_fields"] == ["enable_password"]
        assert await session.scalar(sealed, {"id": account["id"]}) == 1
        # Deleting the account destroys them.
        assert (await client.delete(f"/accounts/{account['id']}", headers=owner)).status_code == 200
        assert await session.scalar(sealed, {"id": account["id"]}) == 0


async def test_left_out_keeps_and_empty_clears(client, owner, safe):
    tpl = await _template(client, owner)
    account = await new_account(
        client,
        owner,
        safe,
        template_id=tpl["id"],
        fields={"enable_password": ENABLE, "site": "Lahore"},
    )
    kept = (await _set(client, owner, account["id"], tpl["id"], port="8443")).json()["data"]
    assert _values(kept) == {"enable_password": None, "site": "Lahore", "port": "8443"}
    cleared = await _set(client, owner, account["id"], tpl["id"], enable_password="", site=None)
    assert _values(cleared.json()["data"]) == {"port": "8443"}


@pytest.mark.parametrize(
    "fields",
    [
        {"port": "http"},
        {"env": "Staging"},
        {"console": "javascript:alert(1)"},
        {"nothing_like_it": "x"},
    ],
)
async def test_a_wrong_value_is_refused(client, owner, safe, fields):
    tpl = await _template(client, owner)
    account = await new_account(client, owner, safe, template_id=tpl["id"])
    assert (await _set(client, owner, account["id"], tpl["id"], **fields)).status_code == 422


async def test_a_required_field_must_be_filled(client, owner, safe):
    tpl = await _template(client, owner, [{"label": "Database", "required": True}])
    account = await new_account(client, owner, safe)
    assert (await _set(client, owner, account["id"], tpl["id"])).status_code == 422
    assert (await _set(client, owner, account["id"], tpl["id"], database="hr")).status_code == 200
    assert (await _set(client, owner, account["id"], tpl["id"], database="")).status_code == 422


async def test_the_template_decides_the_secret_type(client, owner, safe):
    key = await _template(client, owner, [], secret_type="ssh_key")
    account = await new_account(client, owner, safe, template_id=key["id"])
    assert account["secret_type"] == "ssh_key"
    password = await _template(client, owner, [])
    assert (await _set(client, owner, account["id"], password["id"])).status_code == 409


async def test_a_filled_field_cannot_be_stranded_or_exposed(client, owner, safe):
    tpl = await _template(client, owner)
    await new_account(
        client, owner, safe, template_id=tpl["id"], fields={"enable_password": ENABLE}
    )
    enable, *rest = tpl["fields"]

    async def change(fields):
        return await client.patch(f"/templates/{tpl['id']}", headers=owner, json={"fields": fields})

    assert (await change(rest)).status_code == 409
    assert (await change([{**enable, "secret": False}, *rest])).status_code == 409
    # Another label is fine and keeps the key; a field nobody filled may go.
    renamed = await change([{**enable, "label": "Privileged password"}])
    assert renamed.status_code == 200, renamed.text
    assert [f["key"] for f in renamed.json()["data"]["fields"]] == ["enable_password"]
    assert (await client.delete(f"/templates/{tpl['id']}", headers=owner)).status_code == 409


async def test_taking_the_template_off_destroys_its_secrets(client, owner, safe):
    tpl = await _template(client, owner)
    account = await new_account(
        client, owner, safe, template_id=tpl["id"], fields={"enable_password": ENABLE}
    )
    bare = (await _set(client, owner, account["id"], None)).json()["data"]
    assert bare["template"] is None and bare["fields"] == []
    assert (await client.delete(f"/templates/{tpl['id']}", headers=owner)).status_code == 200


async def test_only_permitted_people_change_templates_and_fields(client, owner, make_user, safe):
    tpl = await _template(client, owner)
    account = await new_account(client, owner, safe, template_id=tpl["id"])
    user = await make_user(f"u-{tag()}")
    assert (await client.get("/templates", headers=user)).status_code == 200
    body = {"name": "mine", "fields": []}
    assert (await client.post("/templates", headers=user, json=body)).status_code == 403
    assert (await _set(client, user, account["id"], tpl["id"], site="x")).status_code == 403
