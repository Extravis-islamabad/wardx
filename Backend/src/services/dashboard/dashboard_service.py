"""The home page: headline counts, and the history behind its charts."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from src.contracts.dto.dashboard.dashboard_dto import (
    DashboardActivityDTO,
    DashboardSummaryDTO,
    MonthAccountsDTO,
    WeekActivityDTO,
)
from src.core.context import Actor
from src.core.permissions import ACCESS_VIEW_ALL, SESSIONS_VIEW_ALL
from src.repositories.dashboard.dashboard_repository import DashboardRepository

WEEKS = 6
MONTHS = 6


def _month_back(month: date, count: int) -> date:
    index = month.year * 12 + month.month - 1 - count
    return date(index // 12, index % 12 + 1, 1)


class DashboardService:
    def __init__(self, repo: DashboardRepository) -> None:
        self._repo = repo

    async def summary(self, actor: Actor) -> DashboardSummaryDTO:
        return await self._repo.summary(actor.id)

    async def activity(self, actor: Actor) -> DashboardActivityDTO:
        """Use per week and accounts held at each month's end. Everyone's use only for
        those who may list everyone's check-outs and sessions; otherwise the actor's own."""
        today = datetime.now(UTC).date()
        monday = today - timedelta(days=today.weekday())
        weeks = [monday - timedelta(weeks=n) for n in reversed(range(WEEKS))]
        since = datetime.combine(weeks[0], time.min, UTC)
        own_only = not (actor.can(ACCESS_VIEW_ALL) and actor.can(SESSIONS_VIEW_ALL))
        owner = actor.id if own_only else None
        checkouts = await self._repo.checkouts_per_week(since, owner)
        sessions = await self._repo.sessions_per_week(since, owner)
        added = await self._repo.accounts_added_per_month()
        months = [_month_back(today.replace(day=1), n) for n in reversed(range(MONTHS))]
        return DashboardActivityDTO(
            weeks=[WeekActivityDTO(w, checkouts.get(w, 0), sessions.get(w, 0)) for w in weeks],
            months=[
                MonthAccountsDTO(m, sum(n for month, n in added.items() if month <= m))
                for m in months
            ],
            own_only=own_only,
        )
