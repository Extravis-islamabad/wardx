"""Scheduled reports: making them, who may see them, and what they say."""

from __future__ import annotations

import csv
import hashlib
import io
from datetime import timedelta

import pytest

from src.dependencies.reports import run_due_reports
from src.models import utcnow
from tests.integration.rotation.rotation_support import one, sql
from tests.integration.safes_support import checkout, grant, me, new_account, new_safe, tag


class Reports:
    def __init__(self, client, headers) -> None:
        self.client = client
        self.headers = headers

    async def call(self, method: str, path: str, expect: int = 200, headers=None, **kw):
        resp = await self.client.request(
            method, f"/reports{path}", headers=headers or self.headers, **kw
        )
        assert resp.status_code == expect, resp.text
        return resp

    async def data(self, *args, **kw):
        return (await self.call(*args, **kw)).json()["data"]

    async def add(self, expect: int = 201, **body) -> dict:
        body = {
            "name": f"report-{tag()}",
            "kind": "activity",
            "frequency": "daily",
            "hour": 8,
            "time_zone": "Asia/Karachi",
            **body,
        }
        return (await self.call("POST", "/schedules", expect, json=body)).json().get("data")

    async def make(self, schedule: dict) -> tuple[dict, list[dict]]:
        """Make it now: the schedule afterwards, and the rows of the file."""
        await self.call("POST", f"/schedules/{schedule['id']}/run", 202)
        await run_due_reports()
        after = await self.get(schedule)
        files = await self.data("GET", "/files", params={"schedule_id": schedule["id"]})
        if not files:
            return after, []
        resp = await self.call("GET", f"/files/{files[0]['id']}/download")
        assert hashlib.sha256(resp.content).hexdigest() == files[0]["sha256"]
        rows = [*csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig")))]
        assert len(rows) == files[0]["row_count"]
        return after, rows

    async def get(self, schedule: dict) -> dict:
        found = await self.data("GET", "/schedules")
        return next(s for s in found if s["id"] == schedule["id"])


@pytest.fixture
async def reports(client, admin):
    yield Reports(client, admin)
    await sql("DELETE FROM reports.schedules")


async def owned_account(client, admin, make_user, name: str | None = None):
    """A folder of a second administrator's, with one account: nobody grants to themselves."""
    username = f"owner-{tag()}"
    owner = await make_user(username, "admin")
    folder = await new_safe(client, admin, name)
    perms = ["list", "use", "retrieve", "manage_accounts"]
    await grant(client, admin, folder, "user", (await me(client, owner))["id"], perms)
    return username, owner, folder, await new_account(client, owner, folder)


async def test_only_people_who_see_the_audit_trail_see_reports(reports, client, make_user):
    user = await make_user(f"user-{tag()}")
    auditor = await make_user(f"auditor-{tag()}", "auditor")
    await reports.call("GET", "/schedules", 403, headers=user)
    await reports.call("GET", "/files", 403, headers=user)
    await reports.call("GET", "/schedules", headers=auditor)

    who = await me(client, user)
    assert who["id"] not in {r["id"] for r in await reports.data("GET", "/readers")}
    await reports.add(422, recipients=[who["id"]])
    await reports.add(422, time_zone="Mars/Base")


async def test_a_due_report_is_made_once_and_its_readers_are_told(reports, client, make_user):
    auditor = await make_user(f"auditor-{tag()}", "auditor")
    schedule = await reports.add(recipients=[(await me(client, auditor))["id"]])
    assert schedule["due_at"] and await run_due_reports() == 0

    await sql(
        "UPDATE reports.schedules SET due_at = :at WHERE id = :id",
        at=utcnow() - timedelta(minutes=1),
        id=schedule["id"],
    )
    assert await run_due_reports() == 1
    assert await run_due_reports() == 0
    after = await reports.get(schedule)
    assert after["last_ok"] is True and after["due_at"] == schedule["due_at"]
    mine = (await client.get("/notifications", headers=auditor)).json()["data"]
    assert [n["title"] for n in mine] == [f"Report ready: {schedule['name']}"]

    file = (await reports.data("GET", "/files"))[0]
    await reports.call("GET", f"/files/{file['id']}/download", headers=auditor)
    event = await one(
        "SELECT * FROM audit.events WHERE action = 'report.download' ORDER BY seq DESC LIMIT 1"
    )
    assert event["details"]["sha256"] == file["sha256"]


async def test_credential_use_covers_the_last_whole_day_only(
    reports, client, admin, make_user, monkeypatch
):
    person, owner, _, account = await owned_account(client, admin, make_user)
    taken = await checkout(client, owner, account["id"])
    assert taken.status_code == 201, taken.text
    schedule = await reports.add(kind="credential_use")
    name = f"{account['username']} on {account['target']['name']}"

    _, today = await reports.make(schedule)
    assert name not in {r["account"] for r in today}

    tomorrow = utcnow() + timedelta(days=1)
    monkeypatch.setattr("src.services.reports.report_service.utcnow", lambda: tomorrow)
    _, rows = await reports.make(schedule)
    mine = [r for r in rows if r["account"] == name]
    assert [r["action"] for r in mine] == ["checkout.create"]
    assert mine[0]["person"] == person and mine[0]["folder"]


async def test_the_snapshot_reports_say_how_things_are_now(reports, client, admin, make_user):
    _, _, folder, account = await owned_account(client, admin, make_user, f"=Folder-{tag()}")
    _, access = await reports.make(await reports.add(kind="folder_access"))
    mine = [r for r in access if r["folder_id"] == folder]
    assert mine and all(r["may"] and r["folder"].startswith("'=") for r in mine)

    _, passwords = await reports.make(await reports.add(kind="passwords"))
    row = next(r for r in passwords if r["target"] == account["target"]["name"])
    assert row["account"] == "root" and row["password_age_days"] == "0"


async def test_it_stops_when_its_owner_may_no_longer_see_the_trail(reports, client, make_user):
    auditor = await make_user(f"auditor-{tag()}", "auditor")
    theirs = Reports(client, auditor)
    schedule = await theirs.add()
    uid = (await me(client, auditor))["id"]
    await sql("UPDATE iam.users SET is_active = FALSE WHERE id = :id", id=uid)
    after, rows = await reports.make(schedule)
    assert after["last_ok"] is False and after["due_at"] is None and not rows
    assert "save it again" in after["last_detail"]


async def test_old_files_go_and_a_removed_schedule_takes_the_rest(reports, monkeypatch):
    monkeypatch.setattr("src.services.reports.report_service.FILES_KEPT", 2)
    schedule = await reports.add(kind="passwords", enabled=False)
    assert schedule["due_at"] is None
    for _ in range(3):
        after, _ = await reports.make(schedule)
    assert after["due_at"] is None and after["last_ok"]
    path = {"schedule_id": schedule["id"]}
    assert len(await reports.data("GET", "/files", params=path)) == 2
    await reports.call("DELETE", f"/schedules/{schedule['id']}")
    assert await reports.data("GET", "/files", params=path) == []
