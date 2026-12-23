"""What one request did, shared between the request, the audit service and the activity log.

``ActivityMiddleware`` opens a trace for each API request. ``get_actor`` puts the actor on
it, and ``AuditService.record`` marks it, so the middleware can tell which requests already
left an audit event and record the rest.
"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field

from src.core.context import Actor
from src.core.tenant import DEFAULT_TENANT, TenantContext


@dataclass
class RequestTrace:
    actor: Actor | None = None
    # Outcomes of the audit events the request's own service recorded.
    outcomes: set[str] = field(default_factory=set)
    # The company the request belongs to.
    tenant: TenantContext = DEFAULT_TENANT


_trace: ContextVar[RequestTrace | None] = ContextVar("wardx_request_trace", default=None)


def start_trace() -> RequestTrace:
    trace = RequestTrace()
    _trace.set(trace)
    return trace


def note_actor(actor: Actor) -> None:
    trace = _trace.get()
    if trace is not None:
        trace.actor = actor


def note_tenant(tenant: TenantContext) -> None:
    trace = _trace.get()
    if trace is not None:
        trace.tenant = tenant


def note_event(outcome: str) -> None:
    trace = _trace.get()
    if trace is not None:
        trace.outcomes.add(outcome)
