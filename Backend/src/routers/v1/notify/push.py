"""Notifications on your own phones and computers.

GET    /push/key                 — what the browser needs to turn them on
GET    /push/devices             — where yours appear
POST   /push/devices             — turn them on in this browser
DELETE /push/devices/{id}        — turn them off
POST   /push/devices/{id}/test   — send one to try
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from src.contracts.schemas.requests.notify.push_requests import PushDeviceAdd
from src.contracts.schemas.responses.common import (
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.notify.push_responses import (
    PushDeviceResponse,
    PushKeyResponse,
)
from src.core.permissions import PROFILE_SELF
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.push import PushServiceDep

router = APIRouter(prefix="/push", tags=["push"], responses={**UNAUTHORIZED_RESPONSE})
_GATE = [Depends(require_permission(PROFILE_SELF))]


@router.get(
    "/key",
    response_model=APIResponse[PushKeyResponse],
    dependencies=_GATE,
    summary="What the browser needs to turn notifications on",
)
async def get_push_key(service: PushServiceDep) -> APIResponse[PushKeyResponse]:
    return ok(PushKeyResponse(public_key=await service.public_key()))


@router.get(
    "/devices",
    response_model=APIResponse[list[PushDeviceResponse]],
    dependencies=_GATE,
    summary="Where your notifications appear",
)
async def list_push_devices(
    service: PushServiceDep, actor: ActorDep
) -> APIResponse[list[PushDeviceResponse]]:
    return ok([PushDeviceResponse.model_validate(d) for d in await service.mine(actor)])


@router.post(
    "/devices",
    response_model=APIResponse[PushDeviceResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=_GATE,
    summary="Turn notifications on in this browser",
    responses=VALIDATION_ERROR_RESPONSE,
)
async def add_push_device(
    request: PushDeviceAdd, service: PushServiceDep, actor: ActorDep
) -> APIResponse[PushDeviceResponse]:
    device = await service.add(actor, **request.model_dump())
    return ok(PushDeviceResponse.model_validate(device))


@router.delete(
    "/devices/{device_id}",
    response_model=APIResponse[None],
    dependencies=_GATE,
    summary="Turn notifications off on a device",
    responses=NOT_FOUND_RESPONSE,
)
async def remove_push_device(
    device_id: uuid.UUID, service: PushServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.remove(actor, device_id)
    return ok(None)


@router.post(
    "/devices/{device_id}/test",
    response_model=APIResponse[None],
    dependencies=_GATE,
    summary="Send a notification to try",
    responses=NOT_FOUND_RESPONSE,
)
async def test_push_device(
    device_id: uuid.UUID, service: PushServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.test(actor, device_id)
    return ok(None, "Sent")
