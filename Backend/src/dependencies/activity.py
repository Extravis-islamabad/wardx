"""ASGI middleware that gives every API request an audit event (activity_service.py).

It writes after the response is sent, in its own session: the caller does not wait for it,
and the request's own transaction has already released the audit chain.
"""

from __future__ import annotations

import structlog
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.core.activity import RequestTrace, start_trace
from src.core.config import Settings
from src.core.tenant import tenant_scope
from src.dependencies.audit import build_audit_service
from src.services.audit.activity_service import (
    ActivityService,
    RequestFacts,
    ViewWindow,
    describe,
)

logger = structlog.get_logger(__name__)

_API = "/api/v1"
# Applications fetching credentials: the provider audits each fetch and refusal itself.
_SELF_AUDITED = f"{_API}/provider/"


def _facts(request: Request, status: int) -> RequestFacts:
    params = {k: str(v) for k, v in (request.scope.get("path_params") or {}).items()}
    names = {v: f"{{{k}}}" for k, v in params.items()}
    path = "/".join(names.get(part, part) for part in request.url.path.split("/"))
    endpoint = request.scope.get("endpoint")
    return RequestFacts(
        method=request.method,
        path=path.removeprefix(_API),
        params=params,
        query=dict(request.query_params),
        operation=getattr(endpoint, "__name__", request.method.lower()),
        status=status,
    )


class ActivityMiddleware:
    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self._app = app
        self._window = settings.audit_view_window_seconds
        self._views = ViewWindow()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if (
            scope["type"] != "http"
            or not path.startswith(f"{_API}/")
            or path.startswith(_SELF_AUDITED)
            or scope["method"] == "OPTIONS"
        ):
            await self._app(scope, receive, send)
            return

        trace = start_trace()
        status = 500

        async def _send(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self._app(scope, receive, _send)
        finally:
            await self._record(Request(scope), trace, status)

    async def _record(self, request: Request, trace: RequestTrace, status: int) -> None:
        actor = trace.actor
        if actor is None:
            return  # nobody signed in: sign-in attempts are audited by the auth service
        facts = _facts(request, status)
        event = describe(facts, trace.outcomes)
        if event is None:
            return
        if facts.method == "GET":
            key = (actor.id, event.action, request.url.path, request.url.query)
            if not self._views.is_new(key, self._window):
                return
        try:
            with tenant_scope(trace.tenant):
                async with trace.tenant.session_factory()() as session:
                    await ActivityService(build_audit_service(session)).record(actor, event)
        except Exception:
            # The response is already sent; a gap in the trail must be visible to operators.
            logger.exception("activity_not_recorded", action=event.action, path=facts.path)
