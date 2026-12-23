"""Dashboard response shapes."""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class DashboardSummaryResponse(BaseModel):
    targets: int
    accounts: int
    accounts_without_secret: int
    active_checkouts: int
    pending_requests: int
    my_active_checkouts: int
    my_open_requests: int


class WeekActivityResponse(BaseModel):
    week_start: date
    checkouts: int
    sessions: int


class MonthAccountsResponse(BaseModel):
    month: date
    accounts: int


class DashboardActivityResponse(BaseModel):
    weeks: list[WeekActivityResponse]
    months: list[MonthAccountsResponse]
    own_only: bool
