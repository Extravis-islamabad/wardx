"""Saved custom reports, and the rows of one."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import (
    Text,
    and_,
    any_,
    case,
    cast,
    delete,
    func,
    literal,
    not_,
    or_,
    select,
    update,
)
from sqlalchemy import text as sql_text
from sqlalchemy.exc import DBAPIError, IntegrityError

from src.contracts.dto.reports.custom_report_dto import (
    COUNT,
    LIST,
    TEXT,
    TIME,
    CustomReportDTO,
    DefinitionDTO,
    FilterDTO,
)
from src.errors.exceptions import ConflictError
from src.models import CustomReport, ReportSchedule
from src.repositories.base import BaseRepository
from src.repositories.identity.user_names import display_names
from src.repositories.reports.custom_catalog import DATASETS

SECONDS = 30


class TooSlow(Exception):
    """The report took longer than reports may."""


def _condition(type_: str, expr: Any, f: FilterDTO) -> Any:
    if type_ == TEXT:
        return _text_condition(func.coalesce(cast(expr, Text), ""), f)
    if type_ == LIST:
        items = func.coalesce(func.cardinality(expr), 0)
        held = case((items == 0, False), else_=literal(f.value) == any_(expr))
        return {
            "empty": items == 0,
            "not_empty": items > 0,
            "has": held,
            "has_not": not_(held),
        }[f.op]
    if f.op == "empty":
        return expr.is_(None)
    if f.op == "not_empty":
        return expr.is_not(None)
    if type_ == TIME:
        line = func.now() - func.make_interval(0, 0, 0, f.value)
        return expr >= line if f.op == "last_days" else expr < line
    return {
        "is": lambda: expr == f.value,
        "is_not": lambda: expr.is_distinct_from(f.value),
        "at_least": lambda: expr >= f.value,
        "at_most": lambda: expr <= f.value,
    }[f.op]()


def _text_condition(expr: Any, f: FilterDTO) -> Any:
    if f.op in ("empty", "not_empty"):
        return expr == "" if f.op == "empty" else expr != ""
    values = f.value
    if f.op in ("is", "is_not"):
        found = func.lower(expr).in_([v.lower() for v in values])
        return found if f.op == "is" else not_(found)
    if f.op == "starts_with":
        return or_(*(expr.istartswith(v, autoescape=True) for v in values))
    found = or_(*(expr.icontains(v, autoescape=True) for v in values))
    return found if f.op == "contains" else not_(found)


def rows_query(d: DefinitionDTO, limit: int) -> Any:
    """The SELECT for a definition that has been checked."""
    data = DATASETS[d.dataset]
    shown = [data.columns[c].sql(d.time_zone).label(c) for c in d.columns]
    where = [
        _condition(data.columns[f.column].type, data.columns[f.column].sql(d.time_zone), f)
        for f in d.filters
    ]
    inner = select(*shown).select_from(data.source).where(and_(True, *data.conditions, *where))
    if not d.count_alike and d.sort_by is None and data.order is not None:
        return inner.order_by(data.order).limit(limit)
    # Sorted and counted from outside, where every column has one name.
    found = inner.subquery()
    columns = [found.c[c] for c in d.columns]
    query = select(*columns)
    names = dict(zip(d.columns, columns, strict=True))
    if d.count_alike:
        count = func.count().label(COUNT)
        names[COUNT] = count
        query = select(*columns, count).group_by(*columns)
    order = []
    if d.sort_by:
        by = names[d.sort_by]
        order.append(by.desc().nulls_last() if d.descending else by.asc().nulls_last())
    elif d.count_alike:
        order.append(names[COUNT].desc())
    return query.order_by(*order, *columns).limit(limit)


class CustomReportRepository(BaseRepository):
    async def rows(self, d: DefinitionDTO, limit: int) -> list[tuple[Any, ...]]:
        await self._session.execute(sql_text(f"SET LOCAL statement_timeout = '{SECONDS}s'"))
        try:
            rows = (await self._session.execute(rows_query(d, limit))).all()
        except DBAPIError as exc:
            if "statement timeout" in str(exc.orig):
                raise TooSlow from exc
            raise
        await self._session.execute(sql_text("SET LOCAL statement_timeout = DEFAULT"))
        return [tuple(r) for r in rows]

    # ── Saved ones ──

    async def reports(self, *conditions) -> list[CustomReportDTO]:
        schedules = (
            select(func.count())
            .where(ReportSchedule.custom_id == CustomReport.id)
            .correlate(CustomReport)
            .scalar_subquery()
        )
        rows = (
            await self._session.execute(
                select(CustomReport, schedules)
                .where(*conditions)
                .order_by(func.lower(CustomReport.name))
                .execution_options(populate_existing=True)
            )
        ).all()
        names = await display_names(self._session, {str(r.owner_id) for r, _ in rows})
        return [
            CustomReportDTO(
                id=r.id,
                name=r.name,
                description=r.description,
                definition=r.definition,
                owner_id=r.owner_id,
                owner_name=names.get(str(r.owner_id), ""),
                updated_at=r.updated_at,
                schedules=count,
            )
            for r, count in rows
        ]

    async def report(self, report_id: uuid.UUID) -> CustomReportDTO | None:
        return next(iter(await self.reports(CustomReport.id == report_id)), None)

    async def save(self, report_id: uuid.UUID | None, values: dict[str, Any]) -> uuid.UUID:
        try:
            if report_id is None:
                row = CustomReport(**values)
                self._session.add(row)
                await self._session.flush()
                return row.id
            await self._session.execute(
                update(CustomReport).where(CustomReport.id == report_id).values(**values)
            )
            return report_id
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("A report with this name already exists") from exc

    async def delete(self, report_id: uuid.UUID) -> None:
        await self._session.execute(delete(CustomReport).where(CustomReport.id == report_id))
