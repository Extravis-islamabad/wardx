"""Files kept with an account.

GET    /accounts/{account_id}/files            — their names and sizes
POST   /accounts/{account_id}/files?name=...   — add one; the body is the file itself
DELETE /accounts/{account_id}/files/{file_id}  — delete one

A file is read with a check-out: POST /checkouts/{checkout_id}/files/{file_id}.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.inventory.account_file_responses import AccountFileResponse
from src.core.permissions import ACCESS_USE, INVENTORY_MANAGE, INVENTORY_VIEW
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.inventory import AccountFileServiceDep
from src.services.inventory.account_file_service import MAX_BYTES, InvalidFile

router = APIRouter(prefix="/accounts/{account_id}/files", tags=["inventory"])
_COMMON = {**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE, **NOT_FOUND_RESPONSE}
# An entry of one's own folder takes only ``access.use``; the service tells them apart.
_CHANGE = [Depends(require_permission(INVENTORY_MANAGE, ACCESS_USE))]


async def _body(request: Request) -> bytes:
    out = bytearray()
    async for part in request.stream():
        out += part
        if len(out) > MAX_BYTES:
            raise InvalidFile(f"A file has at most {MAX_BYTES // 1024 // 1024} MB")
    return bytes(out)


@router.get(
    "",
    response_model=APIResponse[list[AccountFileResponse]],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="The files of an account",
    responses=_COMMON,
)
async def list_files(
    account_id: uuid.UUID, service: AccountFileServiceDep, actor: ActorDep
) -> APIResponse[list[AccountFileResponse]]:
    found = await service.list(actor, account_id)
    return ok([AccountFileResponse(**asdict(f)) for f in found])


@router.post(
    "",
    response_model=APIResponse[AccountFileResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=_CHANGE,
    summary="Add a file to an account (the body is the file)",
    responses={**_COMMON, **CONFLICT_RESPONSE, **VALIDATION_ERROR_RESPONSE},
)
async def add_file(
    account_id: uuid.UUID,
    name: Annotated[str, Query(min_length=1, max_length=500)],
    request: Request,
    service: AccountFileServiceDep,
    actor: ActorDep,
) -> APIResponse[AccountFileResponse]:
    added = await service.add(actor, account_id, name, await _body(request))
    return ok(AccountFileResponse(**asdict(added)), "File stored")


@router.delete(
    "/{file_id}",
    response_model=APIResponse[None],
    dependencies=_CHANGE,
    summary="Delete a file of an account",
    responses=_COMMON,
)
async def delete_file(
    account_id: uuid.UUID, file_id: uuid.UUID, service: AccountFileServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete(actor, account_id, file_id)
    return ok(None, "File deleted")
