"""Apps a person connected to PAMX (src/services/identity/connected_app_service.py).

GET    /auth/apps           — yours
POST   /auth/apps           — agree to connect one; gives a code for it
POST   /auth/apps/token     — the app trades code and secret for its tokens (public)
DELETE /auth/apps/current   — the app disconnects itself
DELETE /auth/apps/{app_id}  — disconnect one of yours
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request

from src.contracts.schemas.requests.identity.connected_app_requests import AppCollect, AppConnect
from src.contracts.schemas.responses.common import (
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.identity.auth_responses import TokenPairResponse
from src.contracts.schemas.responses.identity.connected_app_responses import (
    AppCodeResponse,
    ConnectedAppResponse,
)
from src.core.permissions import PROFILE_SELF
from src.dependencies.auth import ActorDep, client_ip, require_permission
from src.dependencies.connected_apps import ConnectedAppServiceDep
from src.routers.v1.identity.mappers import token_response

router = APIRouter(prefix="/auth/apps", tags=["connected apps"])
_SELF = [Depends(require_permission(PROFILE_SELF))]


@router.get(
    "",
    response_model=APIResponse[list[ConnectedAppResponse]],
    dependencies=_SELF,
    summary="The apps you connected",
    responses=UNAUTHORIZED_RESPONSE,
)
async def my_apps(
    service: ConnectedAppServiceDep, actor: ActorDep
) -> APIResponse[list[ConnectedAppResponse]]:
    return ok([ConnectedAppResponse.model_validate(a) for a in await service.mine(actor)])


@router.post(
    "",
    response_model=APIResponse[AppCodeResponse],
    dependencies=_SELF,
    summary="Agree to connect an app",
    responses={**UNAUTHORIZED_RESPONSE, **VALIDATION_ERROR_RESPONSE},
)
async def connect_app(
    request: AppConnect, service: ConnectedAppServiceDep, actor: ActorDep
) -> APIResponse[AppCodeResponse]:
    return ok(AppCodeResponse(code=await service.connect(actor, **request.model_dump())))


@router.post(
    "/token",
    response_model=APIResponse[TokenPairResponse],
    summary="Trade the code and the app's secret for tokens",
    responses={**UNAUTHORIZED_RESPONSE, **VALIDATION_ERROR_RESPONSE},
)
async def app_tokens(
    request: AppCollect, http_request: Request, service: ConnectedAppServiceDep
) -> APIResponse[TokenPairResponse]:
    pair = await service.collect(request.code, request.verifier, client_ip(http_request))
    return ok(token_response(pair))


@router.delete(
    "/current",
    response_model=APIResponse[None],
    dependencies=_SELF,
    summary="Disconnect the app that asks",
    responses={**UNAUTHORIZED_RESPONSE, **NOT_FOUND_RESPONSE},
)
async def disconnect_this(service: ConnectedAppServiceDep, actor: ActorDep) -> APIResponse[None]:
    await service.disconnect(actor, None)
    return ok(None, "Disconnected")


@router.delete(
    "/{app_id}",
    response_model=APIResponse[None],
    dependencies=_SELF,
    summary="Disconnect one of your apps",
    responses={**UNAUTHORIZED_RESPONSE, **NOT_FOUND_RESPONSE},
)
async def disconnect_app(
    app_id: uuid.UUID, service: ConnectedAppServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.disconnect(actor, app_id)
    return ok(None, "Disconnected")
