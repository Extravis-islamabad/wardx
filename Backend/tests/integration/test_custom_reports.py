"""Custom reports: what they may show, their conditions, and making them on a schedule."""

from __future__ import annotations

import csv
import io
import sys

import pytest

from src.contracts.dto.reports.custom_report_dto import OPERATORS, DefinitionDTO, FilterDTO
from src.dependencies.reports import run_due_reports
from src.repositories.reports.custom_catalog import DATASETS
from src.repositories.reports.custom_report_repository import CustomReportRepository
from tests.integration.rotation.rotation_support import one, sql
from tests.integration.safes_support import (
    ALL_PERMS,
    checkout,
    grant,
    me,
    new_account,
    new_safe,
    tag,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")


class Custom:
    def __init__(self, client, headers) -> None:
        self.client = client
        self.headers = headers

    async def call(self, method, path="", expect=200, headers=None, **kw):
        resp = await self.client.request(
            method, f"/reports{path}", headers=headers or self.headers, **kw
        )
        assert resp.status_code == expect, resp.text
        return resp

    async def show(self, dataset, columns, filters=(), expect=200, headers=None, **more):
        body = {"dataset": dataset, "columns": columns, "filters": list(filters), **more}
        resp = await self.call("POST", "/custom/preview", expect, headers, json=body)
        return resp.json()["data"]["rows"] if expect == 200 else resp.json()["error"]

    async def add(self, definition, expect=201, headers=None, **more) -> dict:
        body = {"name": f"custom-{tag()}", "definition": definition, **more}
        resp = await self.call("POST", "/custom", expect, headers, json=body)
        return resp.json().get("data")


def where(column, op, value=None) -> dict:
    return {"column": column, "op": op, "value": value}


@pytest.fixture
async def custom(client, admin):
    yield Custom(client, admin)
    await sql("DELETE FROM reports.schedules")
    await sql("DELETE FROM reports.custom_reports")


@pytest.fixture
async def lab(client, admin, make_user):
    """A folder of its own with two accounts, and someone who may use them."""
    folder = await new_safe(client, admin)
    keeper = await make_user(f"keeper-{tag()}", "admin")
    await grant(client, admin, folder, "user", (await me(client, keeper))["id"], ALL_PERMS)
    accounts = [await new_account(client, keeper, folder) for _ in range(2)]
    for account in accounts:
        account["username"] = f"acc-{tag()}"
        await sql(
            "UPDATE inventory.accounts SET username = :u WHERE id = :i",
            u=account["username"],
            i=account["id"],
        )
    name = await one("SELECT name FROM inventory.safes WHERE id = :i", i=folder)
    return {"id": folder, "folder": name["name"], "all": accounts, "keeper": keeper}


def _sample(type_: str):
    return {"text": ["a_b%"], "number": 3, "time": 7, "yes_no": True, "list": "x"}[type_]


@pytest.mark.parametrize("dataset", sorted(DATASETS))
async def test_every_column_and_every_condition_runs(app, dataset):
    from src.core.db import session_factory

    columns = DATASETS[dataset].columns
    filters = [
        FilterDTO(key, op, _sample(c.type))
        for key, c in columns.items()
        for op in OPERATORS[c.type]
    ]
    async with session_factory()() as session:
        repo = CustomReportRepository(session)
        # The embedded PostgreSQL for Windows knows no zones.
        zone = "UTC" if sys.platform == "win32" else "Asia/Karachi"
        for count in (False, True):
            for sort in (None, [*columns][-1]):
                d = DefinitionDTO(dataset, [*columns], [], count, sort, True, time_zone=zone)
                await repo.rows(d, 5)
        for f in filters:
            await repo.rows(DefinitionDTO(dataset, [f.column], [f]), 5)


async def test_conditions_mean_what_they_say(custom, lab):
    first, second = lab["all"]
    here = where("folder", "is", [lab["folder"].upper()])

    async def names(*filters):
        return {r[0] for r in await custom.show("accounts", ["account"], [here, *filters])}

    both = {first["username"], second["username"]}
    assert await names() == both
    assert await names(where("account", "is", [first["username"]])) == {first["username"]}
    assert await names(where("account", "is_not", [first["username"]])) == {second["username"]}
    assert await names(where("account", "contains", ["%"])) == set()
    assert await names(where("description", "not_contains", ["zebra"])) == both
    assert await names(where("password_set", "last_days", 1)) == both
    assert await names(where("password_set", "before_days", 1)) == set()
    await sql(
        "UPDATE inventory.accounts SET secret_updated_at = NOW() - INTERVAL '95 days',"
        " risk_flags = '{shared}' WHERE id = :i",
        i=first["id"],
    )
    assert await names(where("password_age", "at_least", 90)) == {first["username"]}
    assert await names(where("password_age", "is", 95)) == {first["username"]}
    assert await names(where("risks", "has", "shared")) == {first["username"]}
    assert await names(where("risks", "has_not", "shared")) == {second["username"]}
    assert await names(where("risks", "empty")) == {second["username"]}
    rows = await custom.show(
        "accounts", ["password_age", "account"], [here], sort_by="password_age", descending=True
    )
    assert [r[1] for r in rows] == [first["username"], second["username"]]


async def test_rows_that_are_alike_are_counted(custom, client, lab):
    keeper = lab["keeper"]
    for _ in range(2):
        got = await checkout(client, keeper, lab["all"][0]["id"])
        assert got.status_code == 201
        done = await client.post(f"/checkouts/{got.json()['data']['id']}/checkin", headers=keeper)
        assert done.status_code == 200, done.text
    await checkout(client, keeper, lab["all"][1]["id"])
    rows = await custom.show(
        "checkouts",
        ["folder", "account", "day"],
        [where("folder", "is", [lab["folder"]])],
        count_alike=True,
    )
    assert [(r[1], r[3]) for r in rows] == [
        (lab["all"][0]["username"], 2),
        (lab["all"][1]["username"], 1),
    ]


async def test_nothing_outside_the_catalogue(custom, client, make_user):
    await custom.show("users", ["person"], expect=422)
    await custom.show("people", ["password_hash"], expect=422)
    await custom.show("people", ["person"], [where("password_hash", "is", ["x"])], expect=422)
    await custom.show("people", ["person"], [where("person", "at_least", 1)], expect=422)
    await custom.show("people", ["person"], [where("days_away", "is", "1; DROP")], expect=422)
    await custom.show("people", ["person"], sort_by="email", expect=422)
    await custom.show("events", ["day"], time_zone="x'); --", expect=422)
    user = await make_user(f"u{tag()}")
    await custom.call("GET", "/custom", 403, headers=user)
    await custom.show("people", ["person"], expect=403, headers=user)


async def test_personal_folders_stay_out(custom, client, admin, lab):
    owner = (await me(client, admin))["id"]
    before = await custom.show("accounts", ["account"], [where("folder", "is", [lab["folder"]])])
    assert len(before) == 2
    await sql("UPDATE inventory.safes SET owner_id = :o WHERE id = :i", o=owner, i=lab["id"])
    try:
        for dataset in ("accounts", "members"):
            assert not await custom.show(
                dataset, ["folder"], [where("folder", "is", [lab["folder"]])]
            )
    finally:
        await sql("UPDATE inventory.safes SET owner_id = NULL WHERE id = :i", i=lab["id"])


async def test_saving_exporting_and_scheduling(custom, lab):
    definition = {
        "dataset": "accounts",
        "columns": ["account", "folder"],
        "filters": [where("folder", "is", [lab["folder"]])],
    }
    report = await custom.add(definition)
    await custom.add(definition, 409, name=report["name"].upper())
    body = {"name": report["name"], "definition": {**definition, "columns": ["account"]}}
    changed = (await custom.call("PUT", f"/custom/{report['id']}", json=body)).json()["data"]
    assert changed["definition"]["columns"] == ["account"]

    resp = await custom.call("POST", "/custom/export", json=body)
    rows = [*csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig")))]
    accounts = {a["username"] for a in lab["all"]}
    assert {r["Credential"] for r in rows} == accounts

    when = {"frequency": "daily", "hour": 8, "kind": "custom", "name": f"s-{tag()}"}
    await custom.call("POST", "/schedules", 422, json=when)
    resp = await custom.call("POST", "/schedules", 201, json={**when, "custom_id": report["id"]})
    schedule = resp.json()["data"]
    assert (await custom.call("DELETE", f"/custom/{report['id']}", 409)).status_code == 409
    await custom.call("POST", f"/schedules/{schedule['id']}/run", 202)
    await run_due_reports()
    files = (await custom.call("GET", "/files", params={"schedule_id": schedule["id"]})).json()[
        "data"
    ]
    assert files[0]["row_count"] == 2 and files[0]["period_from"] is None
    resp = await custom.call("GET", f"/files/{files[0]['id']}/download")
    assert all(name in resp.text for name in accounts)
    await custom.call("DELETE", f"/schedules/{schedule['id']}")
    await custom.call("DELETE", f"/custom/{report['id']}")


async def test_the_audit_trail_alone_does_not_open_everything(custom, client, admin, make_user):
    """A role with audit.view only: no sessions, check-outs or requests, also not in files."""
    role = await client.post(
        "/roles",
        headers=admin,
        json={"name": f"trail-{tag()}", "permissions": ["audit.view"]},
    )
    assert role.status_code == 201, role.text
    name = f"reader{tag()}"
    reader = await make_user(name)
    await sql(
        "UPDATE iam.users SET custom_role_id = :r WHERE username = :u",
        r=role.json()["data"]["id"],
        u=name,
    )
    keys = {
        d["key"]
        for d in (await custom.call("GET", "/custom/datasets", headers=reader)).json()["data"]
    }
    assert "events" in keys and not keys & {"sessions", "commands", "checkouts", "requests"}
    sessions = {"dataset": "sessions", "columns": ["person"], "filters": []}
    await custom.show("sessions", ["person"], expect=403, headers=reader)
    await custom.add(sessions, 403, headers=reader)

    report = await custom.add(sessions)
    when = {"frequency": "daily", "hour": 8, "kind": "custom", "custom_id": report["id"]}
    resp = await custom.call("POST", "/schedules", 201, json={**when, "name": f"s-{tag()}"})
    schedule = resp.json()["data"]
    await custom.call("POST", f"/schedules/{schedule['id']}/run", 202)
    await run_due_reports()
    files = (await custom.call("GET", "/files", params={"schedule_id": schedule["id"]})).json()[
        "data"
    ]
    await custom.call("GET", f"/files/{files[0]['id']}/download", 403, headers=reader)
    await custom.call("GET", f"/files/{files[0]['id']}/download")
