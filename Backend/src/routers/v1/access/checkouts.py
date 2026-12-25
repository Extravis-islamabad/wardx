"""Check-outs router — time-boxed use of a privileged credential.

GET  /checkouts                          — page through check-outs (auditors see all)
POST /checkouts                          — check an account out (directly or via a request)
POST /checkouts/{checkout_id}/reveal     — the holder reads the secret (audited, no-store)
POST /checkouts/{checkout_id}/files/{file_id} — the holder reads a file of the account
POST /checkouts/{checkout_id}/checkin    — the holder returns it, or an admin revokes it
"""

from __future__ import annotations

import uuid
from dataclasses import asdict
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Response, status

from src.contracts.dto.access.checkout_dto import CheckoutDTO
from src.contracts.schemas.requests.access.checkout_requests import CheckoutCreate, SecretReveal
from src.contracts.schemas.requests.common import PageParams
from src.contracts.schemas.responses.access.checkout_responses import (
    CheckoutResponse,
    RevealedFieldResponse,
    RevealedFileResponse,
    RevealedSecretResponse,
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
from src.contracts.schemas.responses.dashboard.stats_responses import CheckoutStatsResponse
from src.core.enums import CheckoutStatus
from src.core.permissions import ACCESS_REVOKE, ACCESS_USE, ACCESS_VIEW_ALL
from src.dependencies.access import CheckoutServiceDep
from src.dependencies.auth import ActorDep, require_permission
from src.routers.v1.access.briefs import account_brief_response, user_brief_response

router = APIRouter(prefix="/checkouts", tags=["access"])


def _to_response(dto: CheckoutDTO) -> CheckoutResponse:
    return CheckoutResponse(
        id=dto.id,
        account=account_brief_response(dto.account),
        user=user_brief_response(dto.user),
        request_id=dto.request_id,
        reason=dto.reason,
        status=CheckoutStatus(dto.status),
        checked_out_at=dto.checked_out_at,
        expires_at=dto.expires_at,
        checked_in_at=dto.checked_in_at,
        emergency=dto.emergency,
    )


@router.get(
    "",
    response_model=PaginatedAPIResponse[CheckoutResponse],
    dependencies=[Depends(require_permission(ACCESS_USE, ACCESS_VIEW_ALL))],
    summary="List check-outs",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def list_checkouts(
    service: CheckoutServiceDep,
    actor: ActorDep,
    paging: Annotated[PageParams, Depends()],
    status: CheckoutStatus | None = None,
    mine: bool = False,
) -> PaginatedAPIResponse[CheckoutResponse]:
    rows, total = await service.list(
        actor, page=paging.page, page_size=paging.page_size, status=status, mine=mine
    )
    return PaginatedAPIResponse[CheckoutResponse](
        data=[_to_response(c) for c in rows],
        total=total,
        page=paging.page,
        page_size=paging.page_size,
    )


@router.post(
    "",
    response_model=APIResponse[CheckoutResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_permission(ACCESS_USE))],
    summary="Check out an account",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
        **VALIDATION_ERROR_RESPONSE,
    },
)
async def create_checkout(
    request: CheckoutCreate, service: CheckoutServiceDep, actor: ActorDep
) -> APIResponse[CheckoutResponse]:
    checkout = await service.checkout(
        actor,
        account_id=request.account_id,
        reason=request.reason,
        duration_minutes=request.duration_minutes,
        request_id=request.request_id,
    )
    return ok(_to_response(checkout))


@router.post(
    "/{checkout_id}/reveal",
    response_model=APIResponse[RevealedSecretResponse],
    dependencies=[Depends(require_permission(ACCESS_USE))],
    summary="Reveal the secret of your active check-out",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
    },
)
async def reveal(
    checkout_id: uuid.UUID,
    service: CheckoutServiceDep,
    actor: ActorDep,
    response: Response,
    request: SecretReveal | None = None,
) -> APIResponse[RevealedSecretResponse]:
    # POST, not GET: a reveal is an audited action, and must never be cached or prefetched.
    response.headers["Cache-Control"] = "no-store"
    given = request.lock_password if request else None
    secret = await service.reveal(actor, checkout_id, given.get_secret_value() if given else None)
    return ok(
        RevealedSecretResponse(
            checkout_id=secret.checkout_id,
            username=secret.username,
            secret_type=secret.secret_type,
            value=secret.value,
            expires_at=secret.expires_at,
            fields=[RevealedFieldResponse(**asdict(f)) for f in secret.fields],
            files=[RevealedFileResponse(id=f.id, name=f.name, size=f.size) for f in secret.files],
        )
    )


@router.post(
    "/{checkout_id}/files/{file_id}",
    response_class=Response,
    dependencies=[Depends(require_permission(ACCESS_USE))],
    summary="Read a file kept with the account of your active check-out",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
    },
)
async def read_file(
    checkout_id: uuid.UUID, file_id: uuid.UUID, service: CheckoutServiceDep, actor: ActorDep
) -> Response:
    found, content = await service.read_file(actor, checkout_id, file_id)
    return Response(
        content,
        # Always a download: a file someone uploaded is never shown as a page of PAMX.
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(found.name, safe='')}",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/{checkout_id}/checkin",
    response_model=APIResponse[CheckoutResponse],
    dependencies=[Depends(require_permission(ACCESS_USE, ACCESS_REVOKE))],
    summary="Check in (holder) or revoke (admin) a check-out",
    responses={
        **UNAUTHORIZED_RESPONSE,
        **FORBIDDEN_RESPONSE,
        **NOT_FOUND_RESPONSE,
        **CONFLICT_RESPONSE,
    },
)
async def checkin(
    checkout_id: uuid.UUID, service: CheckoutServiceDep, actor: ActorDep
) -> APIResponse[CheckoutResponse]:
    return ok(_to_response(await service.checkin(actor, checkout_id)))


@router.get(
    "/stats",
    response_model=APIResponse[CheckoutStatsResponse],
    dependencies=[Depends(require_permission(ACCESS_USE, ACCESS_VIEW_ALL))],
    summary="KPI counts over the check-outs you can see",
    responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE},
)
async def checkout_stats(
    service: CheckoutServiceDep, actor: ActorDep
) -> APIResponse[CheckoutStatsResponse]:
    return ok(CheckoutStatsResponse(**asdict(await service.stats(actor))))
