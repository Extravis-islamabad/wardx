"""Everything a signed-in person does that no service audits itself.

Services write the detailed events (``secret.reveal``, ``user.update``) in the same
transaction as the change. This fills in the rest, so no action goes unrecorded:

- opening a page or a record        -> ``<area>.view``
- a refused request (403)           -> ``access.denied``
- a change that failed              -> ``action.failed``
- a change without its own event    -> ``<area>.<operation>``

Screens refresh themselves in the background, so a view counts once per person and place
until they have been away from it for ``audit_view_window_seconds``. Changes, and refused
or failed attempts at them, are always recorded.
"""

from __future__ import annotations

import time
import uuid
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from src.core.context import Actor
from src.services.audit.audit_service import AuditService

_FORBIDDEN = 403
_MAX_VALUE = 200
_MAX_SEEN = 20_000

# Reads the console makes by itself: on every screen, or beside the main read of a screen
# (/dashboard/summary is the dashboard's). Not something more that a person did.
_BACKGROUND_READS = frozenset(
    {
        "/auth/me",
        "/auth/mfa",
        "/notifications",
        "/notifications/unread-count",
        "/safes/tree",
        "/gateway/info",
        "/roles/catalog",
        "/dashboard/activity",
        "/dashboard/attention",
        "/mail-preferences",
        "/push/key",
        "/push/devices",
        "/lock-password",
        "/sessions/{session_id}/live",
    }
)
_OBJECT_TYPES = {"job": "rotation_job", "rule": "command_rule", "member": "safe_member"}


@dataclass(frozen=True)
class RequestFacts:
    method: str
    path: str  # below /api/v1, with parameter names in place of their values
    params: Mapping[str, str]
    query: Mapping[str, str]
    operation: str
    status: int


@dataclass(frozen=True)
class ActivityEvent:
    action: str
    outcome: str
    object_type: str | None
    object_id: uuid.UUID | None
    safe_id: uuid.UUID | None
    details: dict[str, Any]


def _as_uuid(value: str | None) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


def describe(facts: RequestFacts, audited: set[str]) -> ActivityEvent | None:
    """The event a request still needs, or None when it needs none."""
    read = facts.method == "GET"
    failed = facts.status >= 400
    if read and not failed:
        if facts.path in _BACKGROUND_READS or facts.path.endswith("/stats") or audited:
            return None
    elif failed:
        # The service already recorded this failure, with a better reason.
        if "failure" in audited:
            return None
        if read and facts.status != _FORBIDDEN:
            return None  # a missing record or a server error, not an action
    elif audited:
        return None

    area = facts.path.strip("/").split("/")[0].replace("-", "_") or "api"
    if facts.status == _FORBIDDEN:
        action = "access.denied"
    elif failed:
        action = "action.failed"
    elif read:
        action = f"{area}.view"
    else:
        action = f"{area}.{facts.operation}"

    details: dict[str, Any] = {"request": f"{facts.method} {facts.path}"}
    if failed:
        details["status"] = facts.status
    query = {k: v[:_MAX_VALUE] for k, v in facts.query.items() if v}
    if query:
        details["query"] = query
    object_type = object_id = None
    if facts.params:
        name = list(facts.params)[-1]
        kind = name.removesuffix("_id")
        object_id = _as_uuid(facts.params[name])
        if object_id is not None:
            object_type = _OBJECT_TYPES.get(kind, kind)
        else:
            details[name] = facts.params[name][:_MAX_VALUE]
    return ActivityEvent(
        action=action[:80],
        outcome="failure" if failed else "success",
        object_type=object_type,
        object_id=object_id,
        safe_id=_as_uuid(facts.params.get("safe_id")),
        details=details,
    )


class ViewWindow:
    """Remembers recent views, so a screen refreshing itself is one event. Per process."""

    def __init__(self) -> None:
        self._seen: OrderedDict[tuple, float] = OrderedDict()

    def is_new(self, key: tuple, window: float) -> bool:
        now = time.monotonic()
        last = self._seen.pop(key, None)
        self._seen[key] = now
        while len(self._seen) > _MAX_SEEN:
            self._seen.popitem(last=False)
        return last is None or now - last > window


class ActivityService:
    def __init__(self, audit: AuditService) -> None:
        self._audit = audit

    async def record(self, actor: Actor, event: ActivityEvent) -> None:
        await self._audit.record_alone(
            actor,
            event.action,
            object_type=event.object_type,
            object_id=event.object_id,
            outcome=event.outcome,
            details=event.details,
            safe_id=event.safe_id,
        )
