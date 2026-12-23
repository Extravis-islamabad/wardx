"""Dashboard DTOs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class DashboardSummaryDTO:
    targets: int
    accounts: int
    accounts_without_secret: int
    active_checkouts: int
    pending_requests: int
    my_active_checkouts: int
    my_open_requests: int


@dataclass(frozen=True)
class WeekActivityDTO:
    week_start: date
    checkouts: int
    sessions: int


@dataclass(frozen=True)
class MonthAccountsDTO:
    month: date
    accounts: int


@dataclass(frozen=True)
class DashboardActivityDTO:
    # Oldest first; the last week and month are the current, unfinished ones.
    weeks: list[WeekActivityDTO]
    months: list[MonthAccountsDTO]
    # The weekly counts cover only the viewer's own use.
    own_only: bool
