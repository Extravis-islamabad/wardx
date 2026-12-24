"""Custom report request shapes. What a definition may name is checked by the service."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, Field, StringConstraints

from src.contracts.dto.reports.custom_report_dto import DefinitionDTO
from src.contracts.schemas.requests.reports.report_requests import Name

Key = Annotated[str, StringConstraints(min_length=1, max_length=40)]


class ReportFilter(BaseModel):
    column: Key
    op: Key
    value: bool | int | str | list[str] | None = None


class ReportDefinition(BaseModel):
    dataset: Key
    columns: list[Key] = Field(min_length=1, max_length=40)
    filters: list[ReportFilter] = Field(default_factory=list, max_length=20)
    count_alike: bool = False
    sort_by: Key | None = None
    descending: bool = False
    time_zone: str = Field("UTC", min_length=1, max_length=64)

    def dto(self) -> DefinitionDTO:
        values: dict[str, Any] = self.model_dump()
        return DefinitionDTO.of(values)


class CustomReportSave(BaseModel):
    name: Name
    description: str | None = Field(None, max_length=500)
    definition: ReportDefinition


class ReportExport(BaseModel):
    name: Name
    definition: ReportDefinition
