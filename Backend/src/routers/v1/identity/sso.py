"""Signing in through an identity provider (src/services/identity/sso_service.py).

GET  /auth/sso                       — the providers, for the sign-in page (public)
POST /auth/sso/{provider_id}/start   — where to send the browser (public)
GET  /auth/sso/callback              — back from an OpenID Connect provider (public)
POST /auth/sso/acs                   — back from a SAML provider (public)
POST /auth/sso/finish                — tokens for the browser that came back (public)
POST /auth/gateway-password          — a one-time password for SSH, for yourself
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse

from src.contracts.schemas.requests.identity.sso_requests import SsoFinish, SsoStart
from src.contracts.schemas.responses.common import (
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.identity.auth_responses import LoginResultResponse
from src.contracts.schemas.responses.identity.sso_responses import (
    GatewayPasswordResponse,
    SsoOption,
    SsoStartResponse,
)
from src.core.enums import SsoKind
from src.core.permissions import ACCESS_USE
from src.dependencies.auth import ActorDep, client_ip, require_permission
from src.dependencies.sso import GatewayPasswordServiceDep, SsoProviderServiceDep, SsoServiceDep
from src.dependencies.tenant import sso_form
from src.routers.v1.identity.mappers import login_response
from src.transport.sso.claims import SsoError

router = APIRouter(prefix="/auth", tags=["single sign-on"])


def _back(code: str) -> RedirectResponse:
    # After the #, so it reaches no server and no log. GET, also after SAML's POST.
    return RedirectResponse(f"/login#sso={code}", 303, {"Cache-Control": "no-store"})


@router.get(
    "/sso",
    response_model=APIResponse[list[SsoOption]],
    summary="Identity providers people can sign in through",
)
async def sso_options(
    http_request: Request,
    service: SsoProviderServiceDep,
    company: Annotated[str | None, Query(max_length=40)] = None,
) -> APIResponse[list[SsoOption]]:
    if http_request.state.unknown_company:
        return ok([])
    return ok([SsoOption.model_validate(p) for p in await service.enabled()])


@router.get("/sso/callback", summary="Back from an OpenID Connect provider")
async def sso_callback(
    http_request: Request,
    service: SsoServiceDep,
    state: Annotated[str, Query(max_length=200)] = "",
    code: Annotated[str, Query(max_length=8000)] = "",
    error: Annotated[str | None, Query(max_length=500)] = None,
    error_description: Annotated[str | None, Query(max_length=2000)] = None,
) -> RedirectResponse:
    problem = (error_description or error) if error or not code else None
    if not code and not problem:
        problem = "no answer"
    try:
        return _back(
            await service.returned(SsoKind.OIDC, state, code, problem, client_ip(http_request))
        )
    except SsoError:
        return _back("over")


@router.post("/sso/acs", summary="Back from a SAML provider")
async def sso_acs(http_request: Request, service: SsoServiceDep) -> RedirectResponse:
    form = await sso_form(http_request)
    try:
        return _back(
            await service.returned(
                SsoKind.SAML,
                form.get("RelayState", ""),
                form.get("SAMLResponse", ""),
                None,
                client_ip(http_request),
            )
        )
    except SsoError:
        return _back("over")


@router.post(
    "/sso/finish",
    response_model=APIResponse[LoginResultResponse],
    summary="Collect the outcome of a sign-in",
    responses={**UNAUTHORIZED_RESPONSE, **VALIDATION_ERROR_RESPONSE},
)
async def sso_finish(
    request: SsoFinish, http_request: Request, service: SsoServiceDep
) -> APIResponse[LoginResultResponse]:
    return ok(
        login_response(
            await service.finish(request.code, request.verifier, client_ip(http_request))
        )
    )


@router.post(
    "/sso/{provider_id}/start",
    response_model=APIResponse[SsoStartResponse],
    summary="Begin a sign-in",
    responses={**NOT_FOUND_RESPONSE, **VALIDATION_ERROR_RESPONSE},
)
async def sso_start(
    provider_id: uuid.UUID, request: SsoStart, http_request: Request, service: SsoServiceDep
) -> APIResponse[SsoStartResponse]:
    return ok(
        SsoStartResponse(
            url=await service.begin(provider_id, request.challenge, client_ip(http_request))
        )
    )


@router.post(
    "/gateway-password",
    response_model=APIResponse[GatewayPasswordResponse],
    dependencies=[Depends(require_permission(ACCESS_USE))],
    summary="A one-time password for the SSH gateway",
    responses=UNAUTHORIZED_RESPONSE,
)
async def gateway_password(
    service: GatewayPasswordServiceDep, actor: ActorDep
) -> APIResponse[GatewayPasswordResponse]:
    password, until = await service.issue(actor)
    return ok(GatewayPasswordResponse(password=password, expires_at=until))
