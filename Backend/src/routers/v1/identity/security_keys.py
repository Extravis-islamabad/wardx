"""Security keys and passkeys: a second step beside, or instead of, an authenticator app.

POST /auth/mfa/verify/key             — begin the second sign-in step with a key (public)
GET  /auth/mfa/keys                   — your keys
POST /auth/mfa/keys/begin             — begin adding one
POST /auth/mfa/keys                   — finish adding it
POST /auth/mfa/keys/{key_id}/remove   — remove one
POST /auth/mfa/confirm                — ask a key to confirm a change to your second step

The browser needs the answer of each "begin" for navigator.credentials; what it returns goes
to the next call. The address it all happens at is the Origin header, which browsers set
themselves; it has to match what the key signed.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, status

from src.contracts.dto.identity.mfa_dto import KeyAskDTO
from src.contracts.schemas.requests.identity.auth_requests import (
    MfaProof,
    MfaProofBody,
    MfaToken,
    SecurityKeyAdd,
)
from src.contracts.schemas.responses.common import (
    CONFLICT_RESPONSE,
    NOT_FOUND_RESPONSE,
    UNAUTHORIZED_RESPONSE,
    VALIDATION_ERROR_RESPONSE,
    APIResponse,
    ok,
)
from src.contracts.schemas.responses.identity.auth_responses import (
    KeyAskResponse,
    MfaRecoveryCodesResponse,
    SecurityKeyResponse,
)
from src.core.permissions import PROFILE_SELF
from src.dependencies.auth import ActorDep, client_ip, require_permission
from src.dependencies.identity import AuthServiceDep, MfaServiceDep, SecurityKeyServiceDep
from src.routers.v1.identity.mappers import key_answer, proof_of, token_response
from src.services.identity.security_key_service import CONFIRM

router = APIRouter(prefix="/auth/mfa", tags=["auth"])

Origin = Annotated[str | None, Header(max_length=300)]
_SELF = [Depends(require_permission(PROFILE_SELF))]
_RESPONSES = {**UNAUTHORIZED_RESPONSE, **VALIDATION_ERROR_RESPONSE}


def _asked(ask: KeyAskDTO) -> APIResponse[KeyAskResponse]:
    return ok(KeyAskResponse(challenge_id=ask.challenge_id, options=ask.options))


@router.post(
    "/verify/key",
    response_model=APIResponse[KeyAskResponse],
    summary="Begin the second sign-in step with a security key",
    responses=_RESPONSES,
)
async def begin_sign_in_key(
    request: MfaToken, http_request: Request, service: AuthServiceDep, origin: Origin = None
) -> APIResponse[KeyAskResponse]:
    return _asked(
        await service.begin_key(
            mfa_token=request.mfa_token, origin=origin, source_ip=client_ip(http_request)
        )
    )


@router.get(
    "/keys",
    response_model=APIResponse[list[SecurityKeyResponse]],
    dependencies=_SELF,
    summary="Your security keys",
    responses=UNAUTHORIZED_RESPONSE,
)
async def list_keys(
    service: SecurityKeyServiceDep, actor: ActorDep
) -> APIResponse[list[SecurityKeyResponse]]:
    return ok([SecurityKeyResponse.model_validate(k) for k in await service.keys(actor.id)])


@router.post(
    "/keys/begin",
    response_model=APIResponse[KeyAskResponse],
    dependencies=_SELF,
    summary="Begin adding a security key",
    responses=_RESPONSES,
)
async def begin_adding_key(
    service: MfaServiceDep,
    actor: ActorDep,
    request: MfaProofBody | None = None,
    origin: Origin = None,
) -> APIResponse[KeyAskResponse]:
    return _asked(await service.begin_key(actor, origin, proof_of(request)))


@router.post(
    "/keys",
    response_model=APIResponse[MfaRecoveryCodesResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=_SELF,
    summary="Finish adding a security key",
    responses={**_RESPONSES, **CONFLICT_RESPONSE},
)
async def add_key(
    request: SecurityKeyAdd, service: MfaServiceDep, auth: AuthServiceDep, actor: ActorDep
) -> APIResponse[MfaRecoveryCodesResponse]:
    codes = await service.add_key(actor, request.name, key_answer(request))
    # The first one ends every session that proved no second step, this one too.
    tokens = token_response(await auth.tokens_for(actor)) if codes else None
    return ok(MfaRecoveryCodesResponse(recovery_codes=codes, tokens=tokens), "Security key added")


@router.post(
    "/keys/{key_id}/remove",
    response_model=APIResponse[None],
    dependencies=_SELF,
    summary="Remove a security key",
    responses={**_RESPONSES, **CONFLICT_RESPONSE, **NOT_FOUND_RESPONSE},
)
async def remove_key(
    key_id: uuid.UUID, request: MfaProof, service: MfaServiceDep, actor: ActorDep
) -> APIResponse[None]:
    await service.remove_key(actor, key_id, proof_of(request))
    return ok(None, "Security key removed")


@router.post(
    "/confirm",
    response_model=APIResponse[KeyAskResponse],
    dependencies=_SELF,
    summary="Ask one of your security keys to confirm a change",
    responses=_RESPONSES,
)
async def begin_confirming(
    service: SecurityKeyServiceDep, actor: ActorDep, origin: Origin = None
) -> APIResponse[KeyAskResponse]:
    return _asked(await service.begin(actor.id, CONFIRM, origin))
