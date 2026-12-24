"""Headline counts across inventory and access, in one round trip."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import func, select

from src.contracts.dto.dashboard.dashboard_dto import DashboardSummaryDTO
from src.core.enums import CheckoutStatus, RequestStatus
from src.models import AccessRequest, Account, Checkout, GatewaySession, Target
from src.repositories.base import BaseRepository


class DashboardRepository(BaseRepository):
    async def summary(self, user_id: uuid.UUID | None) -> DashboardSummaryDTO:
        active = Checkout.status == CheckoutStatus.ACTIVE
        open_request = AccessRequest.status.in_((RequestStatus.PENDING, RequestStatus.APPROVED))
        row = (
            await self._session.execute(
                select(
                    select(func.count()).where(Target.owner_id.is_(None)).scalar_subquery(),
                    select(func.count()).select_from(Account).scalar_subquery(),
                    select(func.count())
                    .select_from(Account)
                    .where(Account.secret_version == 0)
                    .scalar_subquery(),
                    select(func.count()).select_from(Checkout).where(active).scalar_subquery(),
                    select(func.count())
                    .select_from(AccessRequest)
                    .where(AccessRequest.status == RequestStatus.PENDING)
                    .scalar_subquery(),
                    select(func.count())
                    .select_from(Checkout)
                    .where(active, Checkout.user_id == user_id)
                    .scalar_subquery(),
                    select(func.count())
                    .select_from(AccessRequest)
                    .where(open_request, AccessRequest.requester_id == user_id)
                    .scalar_subquery(),
                )
            )
        ).one()
        return DashboardSummaryDTO(
            targets=row[0],
            accounts=row[1],
            accounts_without_secret=row[2],
            active_checkouts=row[3],
            pending_requests=row[4],
            my_active_checkouts=row[5],
            my_open_requests=row[6],
        )

    async def checkouts_per_week(
        self, since: datetime, user_id: uuid.UUID | None
    ) -> dict[date, int]:
        """Check-outs started per UTC week, keyed by its Monday. ``user_id`` narrows to one user."""
        return await self._per_week(Checkout.checked_out_at, Checkout.user_id, since, user_id)

    async def sessions_per_week(
        self, since: datetime, user_id: uuid.UUID | None
    ) -> dict[date, int]:
        return await self._per_week(
            GatewaySession.started_at, GatewaySession.user_id, since, user_id
        )

    async def _per_week(self, started, owner, since, user_id) -> dict[date, int]:
        week = func.date_trunc("week", func.timezone("UTC", started)).label("week")
        query = select(week, func.count()).where(started >= since).group_by(week)
        if user_id is not None:
            query = query.where(owner == user_id)
        return {row[0].date(): row[1] for row in await self._session.execute(query)}

    async def accounts_added_per_month(self) -> dict[date, int]:
        """Accounts that exist today, by the UTC month they were added."""
        month = func.date_trunc("month", func.timezone("UTC", Account.created_at)).label("month")
        query = select(month, func.count()).select_from(Account).group_by(month)
        return {row[0].date(): row[1] for row in await self._session.execute(query)}
