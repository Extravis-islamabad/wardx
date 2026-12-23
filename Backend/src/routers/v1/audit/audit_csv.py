"""Audit events as CSV."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable

from src.contracts.dto.audit.audit_event_dto import AuditEventDTO

_HEADER = (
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


def _cell(value: object) -> str:
    text = "" if value is None else str(value)
    # A spreadsheet runs a cell that starts like a formula; names here are user-supplied.
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def events_csv(events: Iterable[AuditEventDTO]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(_HEADER)
    for e in events:
        writer.writerow(
            _cell(v)
            for v in (
                e.seq,
                e.occurred_at.isoformat(),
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
        )
    return out.getvalue()
