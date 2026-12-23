"""When scheduled reports are due, and the time they cover."""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from src.services.reports.report_calendar import next_due, period


def plan(frequency: str, *, zone: str = "Asia/Karachi", hour=8, weekday=0, month_day=1):
    return SimpleNamespace(
        frequency=frequency, time_zone=zone, hour=hour, weekday=weekday, month_day=month_day
    )


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


@pytest.mark.parametrize(
    ("schedule", "now", "expected"),
    [
        # 08:00 in Karachi is 03:00 UTC.
        (plan("daily"), "2026-12-24T02:59", "2026-12-24T03:00"),
        (plan("daily"), "2026-12-24T03:00", "2026-12-25T03:00"),
        # Already the 25th in Karachi.
        (plan("daily"), "2026-12-24T20:00", "2026-12-25T03:00"),
        # 24 December 2026 is a Thursday.
        (plan("weekly", weekday=3), "2026-12-24T01:00", "2026-12-24T03:00"),
        (plan("weekly", weekday=3), "2026-12-24T04:00", "2026-12-31T03:00"),
        (plan("weekly", weekday=0), "2026-12-24T04:00", "2026-12-28T03:00"),
        (plan("monthly", month_day=28), "2026-12-24T04:00", "2026-12-28T03:00"),
        (plan("monthly", month_day=1), "2026-12-24T04:00", "2027-01-01T03:00"),
        (plan("monthly", month_day=28), "2027-01-29T04:00", "2027-02-28T03:00"),
        # Clocks went forward in Berlin on 29 March 2026: still 08:00 there.
        (plan("daily", zone="Europe/Berlin"), "2026-03-28T08:00", "2026-03-29T06:00"),
    ],
)
def test_next_due(schedule, now, expected):
    assert next_due(schedule, at(now)) == at(expected)


@pytest.mark.parametrize(
    ("frequency", "start", "end"),
    [
        ("daily", "2026-12-22T19:00", "2026-12-23T19:00"),
        ("weekly", "2026-12-16T19:00", "2026-12-23T19:00"),
        ("monthly", "2026-10-31T19:00", "2026-11-30T19:00"),
    ],
)
def test_the_period_is_whole_local_days(frequency, start, end):
    assert period(plan(frequency), at("2026-12-24T03:00")) == (at(start), at(end))
