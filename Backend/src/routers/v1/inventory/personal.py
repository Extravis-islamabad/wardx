"""Personal folder router: a person's own passwords. Reading and revealing them goes through
the same routes as every account.

PUT    /personal/folder                — your own folder, made if you have none yet
POST   /personal/accounts              — add an entry to it
PATCH  /personal/accounts/{account_id} — change an entry
DELETE /personal/accounts/{account_id} — delete an entry and every version of its password
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status

from src.contracts.schemas.requests.inventory.personal_requests import (
    PersonalEntryCreate,
    PersonalEntryUpdate,
)
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.inventory.account_responses import (
    AccountResponse,
    SafeBriefResponse,
)
from src.core.permissions import ACCESS_USE
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.inventory import PersonalFolderServiceDep
from src.routers.v1.inventory.accounts import account_response

router = APIRouter(
    prefix="/personal", tags=["personal"], dependencies=[Depends(require_permission(ACCESS_USE))]
)
_COMMON = {**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE}
_ENTRY = {**_COMMON, **NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE, **VALIDATION_ERROR_RESPONSE}


@router.put(
    "/folder",
    response_model=APIResponse[SafeBriefResponse],
    summary="Your own folder",
    responses=_COMMON,
)
async def personal_folder(
    service: PersonalFolderServiceDep, actor: ActorDep
) -> APIResponse[SafeBriefResponse]:
    folder = await service.folder(actor)
    return ok(SafeBriefResponse(id=folder.id, name=folder.name))


@router.post(
    "/accounts",
    response_model=APIResponse[AccountResponse],
    status_code=status.HTTP_201_CREATED,
    summary="Add an entry to your own folder",
    responses=_ENTRY,
)
async def add_entry(
    request: PersonalEntryCreate, service: PersonalFolderServiceDep, actor: ActorDep
) -> APIResponse[AccountResponse]:
    return ok(account_response(await service.add(actor, **request.model_dump())))


@router.patch(
    "/accounts/{account_id}",
    response_model=APIResponse[AccountResponse],
    summary="Change an entry of your own folder",
    responses=_ENTRY,
)
async def change_entry(
    account_id: uuid.UUID,
    request: PersonalEntryUpdate,
    service: PersonalFolderServiceDep,
    actor: ActorDep,
) -> APIResponse[AccountResponse]:
    changes = request.model_dump(exclude_unset=True)
    return ok(account_response(await service.change(actor, account_id, changes)))


@router.delete(
    "/accounts/{account_id}",
    response_model=APIResponse[None],
    summary="Delete an entry of your own folder",
    responses=_ENTRY,
)
async def delete_entry(
    account_id: uuid.UUID, service: PersonalFolderServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.remove(actor, account_id)
    return ok(None, "Entry deleted")
