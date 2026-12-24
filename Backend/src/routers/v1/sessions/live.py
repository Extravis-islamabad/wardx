"""Watching sessions while they run, and telling the people in them something.

POST /sessions/{session_id}/watch   — start watching (audited)
GET  /sessions/{session_id}/live    — the recording so far, from piece ``start`` on
POST /sessions/{session_id}/message — show a line to the person in the session
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from src.contracts.schemas.requests.sessions.live_session_requests import SessionMessageSend
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.core.permissions import SESSIONS_TERMINATE, SESSIONS_VIEW_ALL
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.sessions import LiveSessionServiceDep

_ERRORS = {
    **UNAUTHORIZED_RESPONSE,
    **FORBIDDEN_RESPONSE,
    **NOT_FOUND_RESPONSE,
    **CONFLICT_RESPONSE,
}

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.post(
    "/{session_id}/watch",
    response_model=APIResponse[None],
    dependencies=[Depends(require_permission(SESSIONS_VIEW_ALL))],
    summary="Start watching a running session",
    responses=_ERRORS,
)
async def watch_session(
    session_id: uuid.UUID, service: LiveSessionServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.watch(actor, session_id)
    return ok(None)


@router.get(
    "/{session_id}/live",
    dependencies=[Depends(require_permission(SESSIONS_VIEW_ALL))],
    summary="The recording of a running session, from a piece of it on",
    responses=_ERRORS,
)
async def live_session(
    session_id: uuid.UUID,
    service: LiveSessionServiceDep,
    actor: ActorDep,
    start: Annotated[int, Query(ge=0, le=2**31)] = 0,
) -> Response:
    part = await service.part(actor, session_id, start)
    return Response(
        part.data,
        media_type="application/octet-stream",
        headers={
            "X-WardX-Live-Next": str(part.next),
            "X-WardX-Live-State": "ended" if part.ended else "more" if part.more else "live",
            "Cache-Control": "no-store",
        },
    )


@router.post(
    "/{session_id}/message",
    response_model=APIResponse[None],
    dependencies=[Depends(require_permission(SESSIONS_TERMINATE))],
    summary="Show a message to the person in a running session",
    responses={**_ERRORS, **VALIDATION_ERROR_RESPONSE},
)
async def message_session(
    session_id: uuid.UUID,
    request: SessionMessageSend,
    service: LiveSessionServiceDep,
    actor: ActorDep,
) -> APIResponse[None]:
    await service.tell(actor, session_id, request.text)
    return ok(None, "It appears in the session within a few seconds")
