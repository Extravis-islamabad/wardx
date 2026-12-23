"""Tables as CSV."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from src.contracts.dto.audit.audit_event_dto import AuditEventDTO

EVENT_HEADER = (
    "seq",
    "time_utc",
    "actor",
    "action",
    "outcome",
    "object_type",
    "object_id",
    "object_name",
    "source_ip",
    "details",
    "hash",
)


def cell(value: object) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    text = "" if value is None else str(value)
    # A spreadsheet runs a cell that starts like a formula; names here are user-supplied.
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def to_csv(header: Iterable[str], rows: Iterable[Iterable[Any]]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    writer.writerows([cell(v) for v in row] for row in rows)
    return out.getvalue()


def event_row(e: AuditEventDTO) -> tuple[Any, ...]:
    return (
        e.seq,
        e.occurred_at,
        e.actor_name,
        e.action,
        e.outcome,
        e.object_type,
        e.object_id,
        e.object_name,
        e.source_ip,
        json.dumps(e.details, sort_keys=True, ensure_ascii=False),
        e.hash,
    )


def events_csv(events: Iterable[AuditEventDTO]) -> str:
    return to_csv(EVENT_HEADER, (event_row(e) for e in events))
