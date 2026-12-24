"""Reports people put together themselves: checking, showing and saving them.

A definition names columns and conditions from the catalogue, never SQL. Some datasets need a
permission on top of ``audit.view``; it is asked of whoever saves, runs or downloads a report.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import Any
from zoneinfo import ZoneInfo

from src.contracts.dto.reports.custom_report_dto import (
    COUNT,
    LIST,
    NUMBER,
    OPERATORS,
    TEXT,
    TIME,
    WITHOUT_VALUE,
    ColumnDTO,
    CustomReportDTO,
    DatasetDTO,
    DefinitionDTO,
    FilterDTO,
)
from src.contracts.dto.reports.report_dto import TableDTO
from src.core.context import Actor
from src.errors.exceptions import AppError, ConflictError, ForbiddenError, NotFoundError
from src.repositories.reports.custom_catalog import DATASETS
from src.repositories.reports.custom_report_repository import (
    SECONDS,
    CustomReportRepository,
    TooSlow,
)
from src.services.audit.audit_service import AuditService
from src.services.reports.csv_table import to_csv
from src.services.reports.report_builder import ROW_LIMIT

PREVIEW_ROWS = 200


class InvalidReport(AppError):
    status_code = 422
    code = "invalid_report"


def may_read(actor: Actor, dataset: str) -> bool:
    needed = DATASETS[dataset].permission if dataset in DATASETS else None
    return needed is None or actor.can(needed)


def _value(label: str, type_: str, value: Any) -> Any:
    """What a filter compares with, in the shape its column needs."""
    if type_ == TEXT:
        values = value if isinstance(value, list) else [value]
        values = [v.strip() for v in values if isinstance(v, str) and v.strip()]
        if not values or len(values) > 50 or any(len(v) > 300 for v in values):
            raise InvalidReport(f"{label}: give a text to compare with")
        return values
    if type_ == LIST:
        if not isinstance(value, str) or not value.strip() or len(value) > 300:
            raise InvalidReport(f"{label}: give a text to look for")
        return value.strip()
    if type_ in (NUMBER, TIME):
        most = 36_500 if type_ == TIME else 2**53
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= most:
            raise InvalidReport(f"{label}: give a whole number")
        return value
    if not isinstance(value, bool):
        raise InvalidReport(f"{label}: choose yes or no")
    return value


def checked(actor: Actor, d: DefinitionDTO) -> DefinitionDTO:
    """The definition as it will run, or why it cannot."""
    data = DATASETS.get(d.dataset)
    if data is None:
        raise InvalidReport("There is no such data to report on")
    if not may_read(actor, d.dataset):
        raise ForbiddenError(f"You may not see all of: {data.label}")
    columns = list(dict.fromkeys(d.columns))
    unknown = [c for c in (*columns, *(f.column for f in d.filters)) if c not in data.columns]
    if unknown or not columns:
        raise InvalidReport(f"No such column: {unknown[0]}" if unknown else "Choose a column")
    filters = []
    for f in d.filters:
        column = data.columns[f.column]
        if f.op not in OPERATORS[column.type]:
            raise InvalidReport(f"{column.label} cannot be compared that way")
        value = None if f.op in WITHOUT_VALUE else _value(column.label, column.type, f.value)
        filters.append(FilterDTO(f.column, f.op, value))
    if d.sort_by and d.sort_by not in columns and not (d.count_alike and d.sort_by == COUNT):
        raise InvalidReport("Sort by a column that is in the report")
    try:
        ZoneInfo(d.time_zone)
    except (KeyError, ValueError, OSError) as exc:
        raise InvalidReport("Unknown time zone") from exc
    return DefinitionDTO(
        d.dataset, columns, filters, d.count_alike, d.sort_by or None, d.descending, d.time_zone
    )


class CustomReportService:
    def __init__(self, repo: CustomReportRepository, audit: AuditService) -> None:
        self._repo = repo
        self._audit = audit

    # ── Making one ──

    @staticmethod
    def datasets(actor: Actor) -> list[DatasetDTO]:
        return [data.dto(key) for key, data in DATASETS.items() if may_read(actor, key)]

    @staticmethod
    def _columns(d: DefinitionDTO) -> list[ColumnDTO]:
        known = {c.key: c for c in DATASETS[d.dataset].dto(d.dataset).columns}
        counted = [ColumnDTO(COUNT, "Count", NUMBER)] if d.count_alike else []
        return [known[c] for c in d.columns] + counted

    async def _rows(self, d: DefinitionDTO, limit: int) -> tuple[list[tuple[Any, ...]], bool]:
        try:
            rows = await self._repo.rows(d, limit + 1)
        except TooSlow as exc:
            await self._repo.rollback()
            raise InvalidReport(
                f"This report takes longer than {SECONDS} seconds. Ask for fewer days or rows."
            ) from exc
        return rows[:limit], len(rows) > limit

    async def preview(
        self, actor: Actor, d: DefinitionDTO
    ) -> tuple[list[ColumnDTO], list[tuple[Any, ...]], bool]:
        d = checked(actor, d)
        rows, more = await self._rows(d, PREVIEW_ROWS)
        await self._record(actor, "report.preview", None, dataset=d.dataset, columns=d.columns)
        return self._columns(d), rows, more

    async def table(self, actor: Actor, d: DefinitionDTO) -> TableDTO:
        d = checked(actor, d)
        rows, more = await self._rows(d, ROW_LIMIT)
        shown = [[", ".join(v) if isinstance(v, list) else v for v in row] for row in rows]
        return TableDTO(tuple(c.label for c in self._columns(d)), shown, len(rows), more)

    async def export(self, actor: Actor, name: str, d: DefinitionDTO) -> bytes:
        table = await self.table(actor, d)
        await self._record(
            actor,
            "report.export",
            None,
            name=name,
            dataset=d.dataset,
            rows=table.count,
            truncated=table.truncated,
        )
        return to_csv(table.header, table.rows).encode("utf-8-sig")  # Excel needs the mark

    # ── Saved ones ──

    async def reports(self) -> list[CustomReportDTO]:
        return await self._repo.reports()

    async def get(self, report_id: uuid.UUID) -> CustomReportDTO:
        report = await self._repo.report(report_id)
        if report is None:
            raise NotFoundError("Report not found")
        return report

    async def save(
        self,
        actor: Actor,
        report_id: uuid.UUID | None,
        *,
        name: str,
        description: str | None,
        definition: DefinitionDTO,
    ) -> CustomReportDTO:
        if report_id:
            await self.get(report_id)
        d = checked(actor, definition)
        saved = await self._repo.save(
            report_id,
            {
                "name": name,
                "description": (description or "").strip() or None,
                "definition": asdict(d),
                "owner_id": actor.id,
            },
        )
        action = "report.custom_update" if report_id else "report.custom_create"
        await self._record(actor, action, saved, name=name, definition=asdict(d))
        return await self.get(saved)

    async def delete(self, actor: Actor, report_id: uuid.UUID) -> None:
        report = await self.get(report_id)
        if report.schedules:
            raise ConflictError("A schedule makes this report. Remove the schedule first.")
        await self._repo.delete(report_id)
        await self._record(actor, "report.custom_delete", report_id, name=report.name)

    async def _record(
        self, actor: Actor, action: str, report_id: uuid.UUID | None, /, **details: Any
    ) -> None:
        await self._audit.record(
            actor, action, object_type="report", object_id=report_id, details=details
        )
        await self._repo.commit()
