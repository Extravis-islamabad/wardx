"""The request's tenant (company), and with it the database the request works on.

- A signed-in request: the company its token was issued in. Tokens are signed, so a caller
  cannot name another.
- Signing in: the company code typed with the user name.
- Signing in through an identity provider: the same code, then the company in the state that
  goes there and comes back. An app that is being connected: the same, in its code.
- An application asking for a token: the code in front of its client id (``acme/app-1``).

No code, or a token without a company, means the default company. A company that is
suspended or gone refuses every token issued in it.
"""

from __future__ import annotations

import base64
import binascii
import json
from typing import Annotated, Any
from urllib.parse import parse_qsl

from fastapi import Depends, Request

from src.core.activity import note_tenant
from src.core.config import get_settings, resolve_jwt_secret
from src.core.security import token_tenant
from src.core.tenant import DEFAULT_TENANT, TenantContext, enter_tenant
from src.errors.exceptions import UnauthorizedError
from src.services.identity.sso_service import named_tenant
from src.services.platform.tenant_registry import registry
from src.services.provider.provider_errors import InvalidToken

_API = "/api/v1"
_LOGIN = f"{_API}/auth/login"
# These prove who they are with a token in the body.
_BODY_TOKENS = {
    f"{_API}/auth/refresh": "refresh_token",
    f"{_API}/auth/mfa/verify": "mfa_token",
    f"{_API}/auth/mfa/verify/key": "mfa_token",
}
_SSO = f"{_API}/auth/sso"
_SSO_FORM_LIMIT = 1_000_000
_APP_TOKEN = f"{_API}/auth/apps/token"
_PROVIDER = f"{_API}/provider/"
_PROVIDER_TOKEN = f"{_PROVIDER}token"
COMPANY_SEPARATOR = "/"


async def _body(request: Request) -> dict[str, Any]:
    # Starlette keeps the body, so the route still reads it.
    try:
        data = json.loads(await request.body() or b"{}")
    except ValueError:
        return {}  # the route answers 422
    return data if isinstance(data, dict) else {}


def _authorization(request: Request, scheme: str) -> str | None:
    given, _, value = request.headers.get("Authorization", "").partition(" ")
    return value.strip() if given.lower() == scheme else None


async def _of_token(token: Any, *, app: bool = False) -> TenantContext:
    if not isinstance(token, str) or not token:
        return DEFAULT_TENANT
    tenant_id = token_tenant(token, secret=resolve_jwt_secret(get_settings()), app=app)
    if tenant_id is None:
        return DEFAULT_TENANT
    tenant = await registry.by_id(tenant_id)
    if tenant is None:
        raise (
            InvalidToken("Invalid or expired token")
            if app
            else UnauthorizedError("Session is no longer valid")
        )
    return tenant.context()


async def sso_form(request: Request) -> dict[str, str]:
    """The form a SAML provider has the browser post here."""
    body = await request.body()
    if len(body) > _SSO_FORM_LIMIT:
        return {}
    try:
        return dict(parse_qsl(body.decode("ascii"), max_num_fields=20))
    except ValueError:
        return {}


async def _of_sso(request: Request) -> TenantContext:
    step = request.url.path.removeprefix(_SSO).strip("/")
    if step == "":
        return await _of_company(request, request.query_params.get("company"))
    if step.endswith("/start"):
        return await _of_company(request, (await _body(request)).get("company"))
    named = {
        "callback": request.query_params.get("state"),
        "acs": (await sso_form(request)).get("RelayState") if step == "acs" else None,
        "finish": (await _body(request)).get("code") if step == "finish" else None,
    }.get(step)
    return await _of_named(named)


async def _of_named(value: Any) -> TenantContext:
    tenant_id = named_tenant(value)
    tenant = await registry.by_id(tenant_id) if tenant_id else None
    return tenant.context() if tenant else DEFAULT_TENANT


async def _of_company(request: Request, company: Any) -> TenantContext:
    if not isinstance(company, str) or not company.strip():
        return DEFAULT_TENANT
    tenant = await registry.by_code(company)
    request.state.unknown_company = tenant is None
    return tenant.context() if tenant else DEFAULT_TENANT


async def _of_client(request: Request) -> TenantContext:
    # The JSON body wins when both are sent; HTTP Basic is the alternative.
    client_id = (await _body(request)).get("client_id")
    if client_id is None and (basic := _authorization(request, "basic")):
        try:
            client_id = base64.b64decode(basic).decode().partition(":")[0]
        except (binascii.Error, UnicodeDecodeError):
            client_id = None
    if not isinstance(client_id, str):
        return DEFAULT_TENANT
    request.state.client_id = client_id
    code, separator, rest = client_id.partition(COMPANY_SEPARATOR)
    tenant = await registry.by_code(code) if separator else None
    if tenant is None:
        return DEFAULT_TENANT  # an unknown client there, if the code was wrong
    request.state.client_id = rest
    return tenant.context()


async def get_tenant(request: Request) -> TenantContext:
    path = request.url.path
    request.state.unknown_company = False
    request.state.client_id = None
    if path == _LOGIN:
        tenant = await _of_company(request, (await _body(request)).get("company"))
    elif path == _SSO or path.startswith(f"{_SSO}/"):
        tenant = await _of_sso(request)
    elif path == _APP_TOKEN:
        tenant = await _of_named((await _body(request)).get("code"))
    elif path == _PROVIDER_TOKEN:
        tenant = await _of_client(request)
    elif path in _BODY_TOKENS:
        tenant = await _of_token((await _body(request)).get(_BODY_TOKENS[path]))
    else:
        tenant = await _of_token(_authorization(request, "bearer"), app=path.startswith(_PROVIDER))
    enter_tenant(tenant)
    note_tenant(tenant)
    return tenant


TenantDep = Annotated[TenantContext, Depends(get_tenant)]
