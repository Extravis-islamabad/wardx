"""Notifications by e-mail.

GET    /mail-server        — the company's mail server; null when there is none
PUT    /mail-server        — set it up or change it
DELETE /mail-server        — remove it; notifications stay in PAMX only
POST   /mail-server/test   — mail yourself
GET    /mail-preferences   — what you are mailed about
PUT    /mail-preferences   — change that
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from src.contracts.schemas.requests.notify.mail_requests import MailServerSave, MailWishes
from src.contracts.schemas.responses.common import (
    FORBIDDEN_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.notify.mail_responses import (
    MailServerResponse,
    MailWishesResponse,
)
from src.core.permissions import POLICY_MANAGE, PROFILE_SELF
from src.dependencies.auth import ActorDep, require_permission
from src.dependencies.mail import MailServiceDep

_MANAGE = [Depends(require_permission(POLICY_MANAGE))]
_SELF = [Depends(require_permission(PROFILE_SELF))]

router = APIRouter(tags=["mail"], responses={**UNAUTHORIZED_RESPONSE, **FORBIDDEN_RESPONSE})


@router.get(
    "/mail-server",
    response_model=APIResponse[MailServerResponse | None],
    dependencies=_MANAGE,
    summary="The mail server",
)
async def get_mail_server(service: MailServiceDep) -> APIResponse[MailServerResponse | None]:
    server = await service.server()
    return ok(MailServerResponse.model_validate(server) if server else None)


@router.put(
    "/mail-server",
    response_model=APIResponse[MailServerResponse],
    dependencies=_MANAGE,
    summary="Set up the mail server",
    responses=VALIDATION_ERROR_RESPONSE,
)
async def save_mail_server(
    request: MailServerSave, service: MailServiceDep, actor: ActorDep
) -> APIResponse[MailServerResponse]:
    return ok(MailServerResponse.model_validate(await service.save(actor, request.model_dump())))


@router.delete(
    "/mail-server",
    response_model=APIResponse[None],
    dependencies=_MANAGE,
    summary="Remove the mail server",
    responses=NOT_FOUND_RESPONSE,
)
async def delete_mail_server(service: MailServiceDep, actor: ActorDep) -> APIResponse[None]:
    await service.delete(actor)
    return ok(None, "Mail server removed")


@router.post(
    "/mail-server/test",
    response_model=APIResponse[None],
    dependencies=_MANAGE,
    summary="Mail yourself",
    responses={**NOT_FOUND_RESPONSE, **VALIDATION_ERROR_RESPONSE},
)
async def test_mail_server(service: MailServiceDep, actor: ActorDep) -> APIResponse[None]:
    return ok(None, f"Sent to {await service.test(actor)}")


async def _wishes(service: MailServiceDep, actor: ActorDep) -> APIResponse[MailWishesResponse]:
    address, wanted = await service.wishes(actor)
    return ok(MailWishesResponse(address=address, **wanted))


@router.get(
    "/mail-preferences",
    response_model=APIResponse[MailWishesResponse],
    dependencies=_SELF,
    summary="What you are mailed about",
)
async def get_mail_preferences(
    service: MailServiceDep, actor: ActorDep
) -> APIResponse[MailWishesResponse]:
    return await _wishes(service, actor)


@router.put(
    "/mail-preferences",
    response_model=APIResponse[MailWishesResponse],
    dependencies=_SELF,
    summary="Choose what you are mailed about",
    responses=VALIDATION_ERROR_RESPONSE,
)
async def set_mail_preferences(
    request: MailWishes, service: MailServiceDep, actor: ActorDep
) -> APIResponse[MailWishesResponse]:
    await service.wish(actor, request.model_dump())
    return await _wishes(service, actor)
