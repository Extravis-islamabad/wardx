"""The dashboard's chart data: whole weeks and months, scoped to what the viewer may see."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from src.core.db import session_factory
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


async def activity(client, headers) -> dict:
    resp = await client.get("/dashboard/activity", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]


async def test_activity_is_continuous_and_scoped(client, admin, make_user):
    user = await make_user(f"act{tag()}", "user")
    user_id = (await me(client, user))["id"]
    admin_id = (await me(client, admin))["id"]
    safe = await new_safe(client, admin)
    await grant(client, admin, safe, "user", user_id, ALL_PERMS)
    keeper = await make_user(f"kpr{tag()}", "admin")
    await grant(client, keeper, safe, "user", admin_id, ALL_PERMS)
    account = await new_account(client, admin, safe)

    before = await activity(client, admin)
    assert (await checkout(client, user, account["id"])).status_code == 201

    mine, nobody, everyone = (
        await activity(client, user),
        await activity(client, await make_user(f"idl{tag()}", "user")),
        await activity(client, admin),
    )
    assert mine["own_only"] is True and everyone["own_only"] is False
    assert mine["weeks"][-1]["checkouts"] == 1
    assert sum(w["checkouts"] for w in nobody["weeks"]) == 0
    assert everyone["weeks"][-1]["checkouts"] == before["weeks"][-1]["checkouts"] + 1

    starts = [datetime.fromisoformat(w["week_start"]) for w in everyone["weeks"]]
    assert len(starts) == 6 and starts[0].weekday() == 0
    assert all(b - a == timedelta(weeks=1) for a, b in zip(starts, starts[1:], strict=False))
    assert everyone["months"][-1]["month"] == datetime.now(UTC).date().replace(day=1).isoformat()

    # A check-out moved three weeks back lands in that week.
    async with session_factory()() as session:
        await session.execute(
            text(
                "UPDATE access.checkouts SET checked_out_at = checked_out_at - interval '21 days'"
                " WHERE user_id = :u"
            ),
            {"u": user_id},
        )
        await session.commit()
    moved = await activity(client, user)
    assert [w["checkouts"] for w in moved["weeks"]] == [0, 0, 1, 0, 0, 0]


async def test_accounts_per_month_accumulate(client, admin):
    months = (await activity(client, admin))["months"]
    counts = [m["accounts"] for m in months]
    summary = (await client.get("/dashboard/summary", headers=admin)).json()["data"]
    assert len(counts) == 6 and counts == sorted(counts)
    assert counts[-1] == summary["accounts"]
