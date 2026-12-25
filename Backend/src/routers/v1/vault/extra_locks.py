"""Extra locks: credentials that open only with the lock password of one of their people.

GET    /lock-password                       — whether you have set one
PUT    /lock-password                       — set or change yours
DELETE /lock-password                       — for a forgotten one: leave every lock
GET    /extra-locks                         — the locks and who can open them
GET    /extra-locks/people                  — who has a lock password, so can be let in
POST   /extra-locks                         — make one; you are its first member
DELETE /extra-locks/{id}                    — only while no credential is under it
POST   /extra-locks/{id}/members            — let somebody in (members only)
DELETE /extra-locks/{id}/members/{user_id}  — take somebody out
PUT    /accounts/{id}/extra-lock            — put a credential under a lock
POST   /accounts/{id}/extra-lock/remove     — take the lock off
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from pydantic import SecretStr

from src.contracts.schemas.requests.vault.extra_lock_requests import (
    AccountLockPut,
    AccountLockTakeOff,
    ExtraLockCreate,
    ExtraLockMemberAdd,
    LockPasswordSet,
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
from src.contracts.schemas.responses.inventory.account_responses import AccountResponse
from src.contracts.schemas.responses.vault.extra_lock_responses import (
    ExtraLockResponse,
    LockPasswordResponse,
    LockPersonResponse,
)
from src.core.permissions import INVENTORY_MANAGE, PROFILE_SELF
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.extra_locks import ExtraLockServiceDep
from src.routers.v1.inventory.accounts import account_response

_SELF = [Depends(require_permission(PROFILE_SELF))]
_MANAGE = [Depends(require_permission(INVENTORY_MANAGE))]
_ERRORS = {**NOT_FOUND_RESPONSE, **CONFLICT_RESPONSE, **VALIDATION_ERROR_RESPONSE}

router = APIRouter(tags=["extra locks"], responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE})


def _clear(value: SecretStr | None) -> str | None:
    return value.get_secret_value() if value else None


@router.get(
    "/lock-password",
    response_model=APIResponse[LockPasswordResponse],
    dependencies=_SELF,
    summary="Whether you have a lock password",
)
async def get_lock_password(
    service: ExtraLockServiceDep, actor: ActorDep
) -> APIResponse[LockPasswordResponse]:
    return ok(LockPasswordResponse(present=await service.has_password(actor)))


@router.put(
    "/lock-password",
    response_model=APIResponse[None],
    dependencies=_SELF,
    summary="Set or change your lock password",
    responses=_ERRORS,
)
async def set_lock_password(
    request: LockPasswordSet, service: ExtraLockServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.set_password(actor, _clear(request.new), _clear(request.current))
    return ok(None, "Lock password saved")


@router.delete(
    "/lock-password",
    response_model=APIResponse[None],
    dependencies=_SELF,
    summary="Forget your lock password and leave every extra lock",
    responses=_ERRORS,
)
async def forget_lock_password(service: ExtraLockServiceDep, actor: ActorDep) -> APIResponse[None]:
    await service.forget_password(actor)
    return ok(None)


@router.get(
    "/extra-locks",
    response_model=APIResponse[list[ExtraLockResponse]],
    dependencies=_MANAGE,
    summary="The extra locks",
)
async def list_extra_locks(service: ExtraLockServiceDep) -> APIResponse[list[ExtraLockResponse]]:
    return ok([ExtraLockResponse.model_validate(k) for k in await service.list()])


@router.get(
    "/extra-locks/people",
    response_model=APIResponse[list[LockPersonResponse]],
    dependencies=_MANAGE,
    summary="Who has a lock password",
)
async def lock_people(service: ExtraLockServiceDep) -> APIResponse[list[LockPersonResponse]]:
    return ok([LockPersonResponse.model_validate(p) for p in await service.people()])


@router.post(
    "/extra-locks",
    response_model=APIResponse[ExtraLockResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=_MANAGE,
    summary="Make an extra lock",
    responses=_ERRORS,
)
async def create_extra_lock(
    request: ExtraLockCreate, service: ExtraLockServiceDep, actor: ActorDep
) -> APIResponse[ExtraLockResponse]:
    made = await service.create(actor, request.name, request.description, _clear(request.password))
    return ok(ExtraLockResponse.model_validate(made))


@router.delete(
    "/extra-locks/{lock_id}",
    response_model=APIResponse[None],
    dependencies=_MANAGE,
    summary="Delete an extra lock nothing is under",
    responses=_ERRORS,
)
async def delete_extra_lock(
    lock_id: uuid.UUID, service: ExtraLockServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete(actor, lock_id)
    return ok(None)


@router.post(
    "/extra-locks/{lock_id}/members",
    response_model=APIResponse[ExtraLockResponse],
    dependencies=_MANAGE,
    summary="Let somebody open an extra lock",
    responses=_ERRORS,
)
async def add_lock_member(
    lock_id: uuid.UUID, request: ExtraLockMemberAdd, service: ExtraLockServiceDep, actor: ActorDep
) -> APIResponse[ExtraLockResponse]:
    changed = await service.add_member(actor, lock_id, request.user_id, _clear(request.password))
    return ok(ExtraLockResponse.model_validate(changed))


@router.delete(
    "/extra-locks/{lock_id}/members/{user_id}",
    response_model=APIResponse[ExtraLockResponse],
    dependencies=_MANAGE,
    summary="No longer let somebody open an extra lock",
    responses=_ERRORS,
)
async def remove_lock_member(
    lock_id: uuid.UUID, user_id: uuid.UUID, service: ExtraLockServiceDep, actor: ActorDep
) -> APIResponse[ExtraLockResponse]:
    return ok(
        ExtraLockResponse.model_validate(await service.remove_member(actor, lock_id, user_id))
    )


@router.put(
    "/accounts/{account_id}/extra-lock",
    response_model=APIResponse[AccountResponse],
    dependencies=_MANAGE,
    summary="Put a credential under an extra lock",
    responses=_ERRORS,
)
async def lock_account(
    account_id: uuid.UUID, request: AccountLockPut, service: ExtraLockServiceDep, actor: ActorDep
) -> APIResponse[AccountResponse]:
    changed = await service.lock(actor, account_id, request.lock_id, _clear(request.password))
    return ok(account_response(changed))


@router.post(
    "/accounts/{account_id}/extra-lock/remove",
    response_model=APIResponse[AccountResponse],
    dependencies=_MANAGE,
    summary="Take the extra lock off a credential",
    responses=_ERRORS,
)
async def unlock_account(
    account_id: uuid.UUID,
    request: AccountLockTakeOff,
    service: ExtraLockServiceDep,
    actor: ActorDep,
) -> APIResponse[AccountResponse]:
    changed = await service.unlock(
        actor, account_id, _clear(request.password), discard=request.discard
    )
    return ok(account_response(changed))
