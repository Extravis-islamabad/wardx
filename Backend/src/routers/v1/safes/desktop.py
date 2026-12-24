"""What may cross a folder's remote desktops (docs/phase1/REMOTE_DESKTOP.md).

GET /safes/{safe_id}/desktop — the transfers allowed ('list' or safes.manage)
PUT /safes/{safe_id}/desktop — change them ('manage_members' or safes.manage; audited)
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends

from src.contracts.dto.safes.safe_dto import SafeDTO
from src.contracts.schemas.requests.safes.safe_requests import SafeDesktopIn
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.safes.safe_responses import SafeDesktopResponse
from src.core.config import get_settings
from src.core.permissions import INVENTORY_VIEW
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.safes import SafeDesktopServiceDep

router = APIRouter(prefix="/safes/{safe_id}/desktop", tags=["safes"])


def _to_response(dto: SafeDTO) -> SafeDesktopResponse:
    return SafeDesktopResponse(
        safe_id=dto.id,
        desktop_transfers=list(dto.desktop_transfers),
        desktop_keys=dto.desktop_keys,
        available=sorted(get_settings().desktop_transfers),
    )


@router.get(
    "",
    response_model=APIResponse[SafeDesktopResponse],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="Get what may cross a folder's remote desktops",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE, **NOT_FOUND_RESPONSE},
)
async def get_desktop(
    safe_id: uuid.UUID, service: SafeDesktopServiceDep, actor: ActorDep
) -> APIResponse[SafeDesktopResponse]:
    return ok(_to_response(await service.get(actor, safe_id)))


@router.put(
    "",
    response_model=APIResponse[SafeDesktopResponse],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="Change what may cross a folder's remote desktops",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def save_desktop(
    safe_id: uuid.UUID, request: SafeDesktopIn, service: SafeDesktopServiceDep, actor: ActorDep
) -> APIResponse[SafeDesktopResponse]:
    values: dict = {"desktop_transfers": sorted({str(t) for t in request.desktop_transfers})}
    if request.desktop_keys is not None:
        values["desktop_keys"] = request.desktop_keys
    return ok(_to_response(await service.save(actor, safe_id, values)), "Saved")
