"""Log servers router: where the audit trail is sent as it grows.

GET    /log-receivers                      — every log server
POST   /log-receivers                      — add one
PUT    /log-receivers/{receiver_id}        — replace it
DELETE /log-receivers/{receiver_id}        — stop sending to it
POST   /log-receivers/{receiver_id}/test   — send it one event now

They get the audit trail, so keeping them needs ``audit.view`` too.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from src.contracts.schemas.requests.notify.log_receiver_requests import LogReceiverSave
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.notify.log_receiver_responses import (
    LogReceiverResponse,
    LogReceiverTestResponse,
)
from src.core.permissions import AUDIT_VIEW, POLICY_MANAGE
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.log_receivers import LogReceiverServiceDep

_SAVE = {**CONFLICT_RESPONSE, **VALIDATION_ERROR_RESPONSE, **NOT_FOUND_RESPONSE}

router = APIRouter(
    prefix="/log-receivers",
    tags=["log servers"],
    dependencies=[
        Depends(require_permission(POLICY_MANAGE)),
        Depends(require_permission(AUDIT_VIEW)),
    ],
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)


@router.get("", response_model=APIResponse[list[LogReceiverResponse]], summary="List log servers")
async def list_log_receivers(
    service: LogReceiverServiceDep,
) -> APIResponse[list[LogReceiverResponse]]:
    return ok([LogReceiverResponse.model_validate(r) for r in await service.receivers()])


@router.post(
    "",
    response_model=APIResponse[LogReceiverResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Add a log server",
    responses=_SAVE,
)
async def create_log_receiver(
    request: LogReceiverSave, service: LogReceiverServiceDep, actor: ActorDep
) -> APIResponse[LogReceiverResponse]:
    saved = await service.save(actor, None, request.model_dump())
    return ok(LogReceiverResponse.model_validate(saved))


@router.put(
    "/{receiver_id}",
    response_model=APIResponse[LogReceiverResponse],
    summary="Replace a log server",
    responses=_SAVE,
)
async def update_log_receiver(
    receiver_id: uuid.UUID,
    request: LogReceiverSave,
    service: LogReceiverServiceDep,
    actor: ActorDep,
) -> APIResponse[LogReceiverResponse]:
    saved = await service.save(actor, receiver_id, request.model_dump())
    return ok(LogReceiverResponse.model_validate(saved))


@router.delete(
    "/{receiver_id}",
    response_model=APIResponse[None],
    summary="Remove a log server",
    responses=NOT_FOUND_RESPONSE,
)
async def delete_log_receiver(
    receiver_id: uuid.UUID, service: LogReceiverServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete(actor, receiver_id)
    return ok(None, "Log server removed")


@router.post(
    "/{receiver_id}/test",
    response_model=APIResponse[LogReceiverTestResponse],
    summary="Send one event now",
    responses=NOT_FOUND_RESPONSE,
)
async def test_log_receiver(
    receiver_id: uuid.UUID, service: LogReceiverServiceDep, actor: ActorDep
) -> APIResponse[LogReceiverTestResponse]:
    problem = await service.test(actor, receiver_id)
    return ok(LogReceiverTestResponse(ok=problem is None, problem=problem))
