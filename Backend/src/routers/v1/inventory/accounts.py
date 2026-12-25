"""Privileged accounts router.

GET    /accounts                     — page through accounts (target, safe, search)
GET    /accounts/for-site            — those for the web site someone is on
GET    /accounts/{account_id}        — one account
POST   /accounts                     — add an account, optionally with its secret
PATCH  /accounts/{account_id}        — change check-out policy
PUT    /accounts/{account_id}/star   — star it for yourself (DELETE: unstar)
POST   /accounts/{account_id}/open   — note that you opened it (your recent list)
PUT    /accounts/{account_id}/secret — store a new secret version
PUT    /accounts/{account_id}/fields — its template and the values of its fields
DELETE /accounts/{account_id}        — delete an account and every secret version
"""

from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from src.contracts.dto.inventory.account_dto import AccountDTO, AccountFilterDTO
from src.contracts.schemas.requests.common import PageParams
from src.contracts.schemas.requests.inventory.account_requests import (
    AccountCreate,
    AccountFieldsSet,
    AccountUpdate,
    SecretSet,
)
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    PaginatedAPIResponse,
    ok,
)
from src.contracts.schemas.responses.dashboard.stats_responses import AccountStatsResponse
from src.contracts.schemas.responses.inventory.account_responses import (
    AccountFieldResponse,
    AccountResponse,
    SafeBriefResponse,
    TargetBriefResponse,
    TemplateBriefResponse,
)
from src.core.enums import AccountShelf
from src.core.permissions import INVENTORY_MANAGE, INVENTORY_VIEW
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.inventory import AccountServiceDep, AccountShelfServiceDep

router = APIRouter(prefix="/accounts", tags=["inventory"])


def account_response(dto: AccountDTO, starred: bool = False) -> AccountResponse:
    """Shared with the break-glass router."""
    template = dto.template
    return AccountResponse(
        id=dto.id,
        target=TargetBriefResponse(
            id=dto.target.id,
            name=dto.target.name,
            address=dto.target.address,
            platform=dto.target.platform,
            protocol=dto.target.protocol,
        ),
        safe=SafeBriefResponse(id=dto.safe.id, name=dto.safe.name),
        username=dto.username,
        secret_type=dto.secret_type,
        description=dto.description,
        has_secret=dto.has_secret,
        secret_version=dto.secret_version,
        secret_updated_at=dto.secret_updated_at,
        requires_approval=dto.requires_approval,
        exclusive_checkout=dto.exclusive_checkout,
        max_checkout_minutes=dto.max_checkout_minutes,
        active_checkouts=dto.active_checkouts,
        extra_lock=dto.extra_lock.name if dto.extra_lock else None,
        created_at=dto.created_at,
        rotation_interval_days=dto.rotation_interval_days,
        rotate_after_use=dto.rotate_after_use,
        password_length=dto.password_length,
        reconcile_account_id=dto.reconcile_account_id,
        sync_status=dto.sync_status,
        last_verified_at=dto.last_verified_at,
        last_verify_method=dto.last_verify_method,
        last_rotated_at=dto.last_rotated_at,
        last_rotation_status=dto.last_rotation_status,
        rotation_status=dto.rotation_status,
        risk_flags=list(dto.risk_flags),
        template=TemplateBriefResponse(id=template.id, name=template.name) if template else None,
        fields=[
            AccountFieldResponse(
                key=f.key,
                label=f.label,
                kind=f.kind,
                secret=f.secret,
                filled=f.key in (dto.secret_fields if f.secret else dto.field_values),
                value=None if f.secret else dto.field_values.get(f.key),
            )
            for f in (template.fields if template else ())
        ],
        personal=dto.target.personal,
        starred=starred,
    )


@router.get(
    "",
    response_model=PaginatedAPIResponse[AccountResponse],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="List privileged accounts",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def list_accounts(
    service: AccountServiceDep,
    shelves: AccountShelfServiceDep,
    actor: ActorDep,
    paging: Annotated[PageParams, Depends()],
    target_id: uuid.UUID | None = None,
    safe_id: uuid.UUID | None = None,
    include_subfolders: bool = False,
    shelf: AccountShelf | None = None,
    search: Annotated[str | None, Query(max_length=100)] = None,
) -> PaginatedAPIResponse[AccountResponse]:
    rows, total = await service.list(
        actor,
        AccountFilterDTO(
            target_id=target_id,
            safe_id=safe_id,
            include_subfolders=include_subfolders,
            shelf=shelf,
            search=search,
        ),
        page=paging.page,
        page_size=paging.page_size,
    )
    starred = await shelves.starred(actor, [a.id for a in rows])
    return PaginatedAPIResponse[AccountResponse](
        data=[account_response(a, a.id in starred) for a in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.get(
    "/stats",
    response_model=APIResponse[AccountStatsResponse],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="KPI counts over the accounts you can list",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def account_stats(
    service: AccountServiceDep, actor: ActorDep
) -> APIResponse[AccountStatsResponse]:
    return ok(AccountStatsResponse(**asdict(await service.stats(actor))))


@router.get(
    "/for-site",
    response_model=APIResponse[list[AccountResponse]],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="The accounts you see for a web site, by its exact host name",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE, **VALIDATION_ERROR_RESPONSE},
)
async def accounts_for_site(
    service: AccountServiceDep,
    actor: ActorDep,
    host: Annotated[str, Query(max_length=253, pattern=r"^[a-z0-9.:-]+$")],
) -> APIResponse[list[AccountResponse]]:
    return ok([account_response(a) for a in await service.for_site(actor, host)])


@router.get(
    "/{account_id}",
    response_model=APIResponse[AccountResponse],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="Get a privileged account",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE, **NOT_FOUND_RESPONSE},
)
async def get_account(
    account_id: uuid.UUID,
    service: AccountServiceDep,
    shelves: AccountShelfServiceDep,
    actor: ActorDep,
) -> APIResponse[AccountResponse]:
    account = await service.get_visible(actor, account_id)
    return ok(account_response(account, bool(await shelves.starred(actor, [account_id]))))


_SHELF_RESPONSES = {**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE, **NOT_FOUND_RESPONSE}


@router.put(
    "/{account_id}/star",
    response_model=APIResponse[None],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="Star an account for yourself",
    responses=_SHELF_RESPONSES,
)
async def star_account(
    account_id: uuid.UUID, shelves: AccountShelfServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await shelves.set_star(actor, account_id, True)
    return ok(None)


@router.delete(
    "/{account_id}/star",
    response_model=APIResponse[None],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="Remove your star from an account",
    responses=_SHELF_RESPONSES,
)
async def unstar_account(
    account_id: uuid.UUID, shelves: AccountShelfServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await shelves.set_star(actor, account_id, False)
    return ok(None)


@router.post(
    "/{account_id}/open",
    response_model=APIResponse[None],
    dependencies=[Depends(require_permission(INVENTORY_VIEW))],
    summary="Note that you opened an account (feeds your recent list)",
    responses=_SHELF_RESPONSES,
)
async def open_account(
    account_id: uuid.UUID, shelves: AccountShelfServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await shelves.record_open(actor, account_id)
    return ok(None)


@router.post(
    "",
    response_model=APIResponse[AccountResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(INVENTORY_MANAGE))],
    summary="Create a privileged account",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def create_account(
    request: AccountCreate, service: AccountServiceDep, actor: ActorDep
) -> APIResponse[AccountResponse]:
    account = await service.create(
        actor,
        request.model_dump(exclude={"secret", "snmp", "template_id", "fields"}),
        request.secret,
        request.snmp.model_dump(exclude_none=True) if request.snmp else None,
        request.template_id,
        request.fields,
    )
    return ok(account_response(account))


@router.patch(
    "/{account_id}",
    response_model=APIResponse[AccountResponse],
    dependencies=[Depends(require_permission(INVENTORY_MANAGE))],
    summary="Update an account's check-out policy",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def update_account(
    account_id: uuid.UUID, request: AccountUpdate, service: AccountServiceDep, actor: ActorDep
) -> APIResponse[AccountResponse]:
    changes = request.model_dump(exclude_unset=True)
    return ok(account_response(await service.update(actor, account_id, changes)))


@router.put(
    "/{account_id}/secret",
    response_model=APIResponse[AccountResponse],
    dependencies=[Depends(require_permission(INVENTORY_MANAGE))],
    summary="Store a new secret version for an account",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def set_secret(
    account_id: uuid.UUID, request: SecretSet, service: AccountServiceDep, actor: ActorDep
) -> APIResponse[AccountResponse]:
    snmp = request.snmp.model_dump(exclude_none=True) if request.snmp else None
    account = await service.set_secret(actor, account_id, request.value, snmp)
    return ok(account_response(account), "Secret stored")


@router.put(
    "/{account_id}/fields",
    response_model=APIResponse[AccountResponse],
    dependencies=[Depends(require_permission(INVENTORY_MANAGE))],
    summary="Set an account's template and the values of its fields",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def set_fields(
    account_id: uuid.UUID, request: AccountFieldsSet, service: AccountServiceDep, actor: ActorDep
) -> APIResponse[AccountResponse]:
    account = await service.set_fields(actor, account_id, request.template_id, request.fields)
    return ok(account_response(account))


@router.delete(
    "/{account_id}",
    response_model=APIResponse[None],
    dependencies=[Depends(require_permission(INVENTORY_MANAGE))],
    summary="Delete an account and every version of its secret",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
    },
)
async def delete_account(
    account_id: uuid.UUID, service: AccountServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.delete(actor, account_id)
    return ok(None, "Credential and its secrets deleted")
