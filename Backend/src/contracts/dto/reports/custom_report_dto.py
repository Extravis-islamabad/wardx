"""Custom report DTOs: what people put together themselves."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

TEXT = "text"
NUMBER = "number"
TIME = "time"
YES_NO = "yes_no"
LIST = "list"

# What a filter can ask of each type of column.
OPERATORS: dict[str, tuple[str, ...]] = {
    TEXT: ("is", "is_not", "contains", "not_contains", "starts_with", "empty", "not_empty"),
    NUMBER: ("is", "is_not", "at_least", "at_most", "empty", "not_empty"),
    TIME: ("last_days", "before_days", "empty", "not_empty"),
    YES_NO: ("is",),
    LIST: ("has", "has_not", "empty", "not_empty"),
}
WITHOUT_VALUE = frozenset({"empty", "not_empty"})
# The column that counts rows that are alike.
COUNT = "count"


@dataclass(frozen=True)
class FilterDTO:
    column: str
    op: str
    value: Any = None


@dataclass(frozen=True)
class DefinitionDTO:
    """What to look at, which columns, which rows, and in what order."""

    dataset: str
    columns: list[str]
    filters: list[FilterDTO] = field(default_factory=list)
    # Rows with the same values become one, with how many there were.
    count_alike: bool = False
    sort_by: str | None = None
    descending: bool = False
    # What a day is.
    time_zone: str = "UTC"

    @classmethod
    def of(cls, values: dict[str, Any]) -> DefinitionDTO:
        return cls(**{**values, "filters": [FilterDTO(**f) for f in values.get("filters", [])]})


@dataclass(frozen=True)
class ColumnDTO:
    key: str
    label: str
    type: str
    # Everything it can be, when that is a short list.
    choices: tuple[str, ...] = ()


@dataclass(frozen=True)
class DatasetDTO:
    key: str
    label: str
    hint: str
    columns: list[ColumnDTO]


@dataclass(frozen=True)
class CustomReportDTO:
    id: uuid.UUID
    name: str
    description: str | None
    definition: dict[str, Any]
    owner_id: uuid.UUID
    owner_name: str
    updated_at: datetime
    # How many schedules make it.
    schedules: int = 0
