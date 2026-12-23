"""Sign-in networks router: where people may sign in from (administrators only).

GET    /sign-in-networks               — every network, and the caller's own address
POST   /sign-in-networks               — add one (refused if it would shut the caller out)
PUT    /sign-in-networks/{network_id}  — replace it (the same)
DELETE /sign-in-networks/{network_id}  — remove it (the same)
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from src.contracts.schemas.requests.identity.sign_in_network_requests import SignInNetworkSave
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.identity.sign_in_network_responses import (
    SignInNetworkResponse,
    SignInNetworksResponse,
)
from src.core.permissions import ROLES_MANAGE
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.identity import SignInNetworkServiceDep

router = APIRouter(
    prefix="/sign-in-networks",
    tags=["sign-in networks"],
    dependencies=[Depends(require_permission(ROLES_MANAGE))],
)
_WRITE = {
    **UNAUTHORIZED_RESPONSE,
    **FORBIDDEN_RESPONSE,
    **CONFLICT_RESPONSE,
    **VALIDATION_ERROR_RESPONSE,
}


@router.get(
    "",
    response_model=APIResponse[SignInNetworksResponse],
    summary="List sign-in networks",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def list_networks(
    service: SignInNetworkServiceDep, actor: ActorDep
) -> APIResponse[SignInNetworksResponse]:
    networks = [SignInNetworkResponse.model_validate(n) for n in await service.list()]
    return ok(SignInNetworksResponse(networks=networks, your_address=actor.source_ip))


@router.post(
    "",
    response_model=APIResponse[SignInNetworkResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Add a sign-in network",
    responses=_WRITE,
)
async def create_network(
    request: SignInNetworkSave, service: SignInNetworkServiceDep, actor: ActorDep
) -> APIResponse[SignInNetworkResponse]:
    network = await service.create(actor, request.model_dump())
    return ok(SignInNetworkResponse.model_validate(network))


@router.put(
    "/{network_id}",
    response_model=APIResponse[SignInNetworkResponse],
    summary="Replace a sign-in network",
    responses={**_WRITE, **NOT_FOUND_RESPONSE},
)
async def update_network(
    network_id: uuid.UUID,
    request: SignInNetworkSave,
    service: SignInNetworkServiceDep,
    actor: ActorDep,
) -> APIResponse[SignInNetworkResponse]:
    network = await service.update(actor, network_id, request.model_dump())
    return ok(SignInNetworkResponse.model_validate(network))


@router.delete(
    "/{network_id}",
    response_model=APIResponse[None],
    summary="Remove a sign-in network",
    responses={**_WRITE, **NOT_FOUND_RESPONSE},
)
async def delete_network(
    network_id: uuid.UUID, service: SignInNetworkServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete(actor, network_id)
    return ok(None, "Network removed")
