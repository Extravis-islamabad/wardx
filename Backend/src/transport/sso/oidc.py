"""Signing in with OpenID Connect: the authorization code flow with PKCE.

Endpoints come from the issuer's discovery document. The ID token is accepted only with a
signature from the issuer's published keys, for this client and for the nonce of this sign-in.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

import jwt

from src.contracts.dto.identity.sso_dto import SsoPersonDTO, SsoProviderDTO
from src.transport.sso.claims import SsoError, look, many, one
from src.transport.tickets.https_client import HttpsClient, TicketSystemError

# Signed with the provider's private key: never "none", never a shared secret.
_ALGORITHMS = ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "EdDSA"]
_KEEP_SECONDS = 600
_LEEWAY = 60


@dataclass(frozen=True)
class Endpoints:
    authorization: str
    token: str
    keys: str
    userinfo: str | None
    basic_login: bool


@dataclass
class _Known:
    at: dict[tuple[str, str], tuple[float, Endpoints]] = field(default_factory=dict)


_known = _Known()


async def _call(
    url: str, ca_pem: str | None, method: str = "GET", body: bytes | None = None, **headers: str
) -> Any:
    parts = urlsplit(url)
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    try:
        there = HttpsClient(f"{parts.scheme}://{parts.netloc}", ca_pem)
        status, data = await there.call(
            method,
            path,
            {"Accept": "application/json", **{k.replace("_", "-"): v for k, v in headers.items()}},
            body,
        )
        return there.checked(status, data)
    except TicketSystemError as exc:
        raise SsoError(str(exc)) from exc


async def discover(issuer: str, ca_pem: str | None) -> Endpoints:
    key = (issuer, hashlib.sha256((ca_pem or "").encode()).hexdigest())
    if (kept := _known.at.get(key)) and kept[0] > time.monotonic():
        return kept[1]
    said = await _call(f"{issuer.rstrip('/')}/.well-known/openid-configuration", ca_pem)
    if not isinstance(said, dict):
        raise SsoError("The issuer's discovery document is not one")
    if said.get("issuer") != issuer:
        raise SsoError(f"The issuer calls itself {said.get('issuer')}: enter exactly that")
    try:
        found = Endpoints(
            authorization=said["authorization_endpoint"],
            token=said["token_endpoint"],
            keys=said["jwks_uri"],
            userinfo=said.get("userinfo_endpoint"),
            basic_login="client_secret_post"
            not in said.get("token_endpoint_auth_methods_supported", []),
        )
    except KeyError as exc:
        raise SsoError(f"The issuer's discovery document lacks {exc.args[0]}") from exc
    if any(not str(u).startswith("https://") for u in (found.authorization, found.token)):
        raise SsoError("The issuer's addresses do not start with https://")
    _known.at[key] = (time.monotonic() + _KEEP_SECONDS, found)
    return found


async def sign_in_url(provider: SsoProviderDTO, state: str, nonce: str, code_verifier: str) -> str:
    there = await discover(provider.issuer, provider.ca_pem)
    digest = hashlib.sha256(code_verifier.encode()).digest()
    asked = {
        "response_type": "code",
        "client_id": provider.client_id,
        "redirect_uri": provider.return_url,
        "scope": provider.scopes,
        "state": state,
        "nonce": nonce,
        "code_challenge": base64.urlsafe_b64encode(digest).decode().rstrip("="),
        "code_challenge_method": "S256",
    }
    joint = "&" if urlsplit(there.authorization).query else "?"
    return there.authorization + joint + urlencode(asked)


async def _claims(
    provider: SsoProviderDTO, there: Endpoints, id_token: str, nonce: str
) -> dict[str, Any]:
    try:
        header = jwt.get_unverified_header(id_token)
        if header.get("alg") not in _ALGORITHMS:
            raise SsoError(f"The provider signs with {header.get('alg')}, which PAMX refuses")
        published = await _call(there.keys, provider.ca_pem)
        keys = [
            k
            for k in jwt.PyJWKSet.from_dict(published).keys
            if k.public_key_use in (None, "sig")
            and (header.get("kid") is None or k.key_id == header["kid"])
        ]
        if len(keys) != 1:
            raise SsoError("The provider's token names a key it does not publish")
        claims = jwt.decode(
            id_token,
            keys[0].key,
            algorithms=[header["alg"]],
            audience=provider.client_id,
            issuer=provider.issuer,
            leeway=_LEEWAY,
            options={"require": ["exp", "iat", "sub", "aud", "iss"]},
        )
    except (jwt.PyJWTError, TypeError, AttributeError) as exc:
        raise SsoError(f"The provider's token is not valid: {exc}") from exc
    if claims.get("nonce") != nonce:
        raise SsoError("The provider's token belongs to another sign-in")
    several = isinstance(claims["aud"], list) and len(claims["aud"]) > 1
    if (several or "azp" in claims) and claims.get("azp") != provider.client_id:
        raise SsoError("The provider's token was issued to another application")
    return claims


async def person(
    provider: SsoProviderDTO, client_secret: str, code: str, nonce: str, code_verifier: str
) -> SsoPersonDTO:
    """Who signed in, in exchange for the code the browser brought back."""
    there = await discover(provider.issuer, provider.ca_pem)
    form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": provider.return_url,
        "code_verifier": code_verifier,
    }
    headers = {"Content_Type": "application/x-www-form-urlencoded"}
    if there.basic_login:
        login = f"{quote(provider.client_id, safe='')}:{quote(client_secret, safe='')}"
        headers["Authorization"] = f"Basic {base64.b64encode(login.encode()).decode()}"
    else:
        form |= {"client_id": provider.client_id, "client_secret": client_secret}
    answer = await _call(there.token, provider.ca_pem, "POST", urlencode(form).encode(), **headers)
    if not isinstance(answer, dict) or not isinstance(answer.get("id_token"), str):
        raise SsoError("The provider sent no ID token")
    claims = await _claims(provider, there, answer["id_token"], nonce)
    wanted = (provider.claim_username, provider.claim_groups, provider.claim_email)
    if (
        there.userinfo
        and isinstance(answer.get("access_token"), str)
        and any(w and look(claims, w) is None for w in wanted)
    ):
        more = await _call(
            there.userinfo, provider.ca_pem, Authorization=f"Bearer {answer['access_token']}"
        )
        if isinstance(more, dict) and more.get("sub") == claims["sub"]:
            claims = {**more, **claims}
    username = one(claims, provider.claim_username)
    if username is None:
        raise SsoError(f"The provider sent no {provider.claim_username or 'user name'}")
    return SsoPersonDTO(
        subject=str(claims["sub"]),
        username=username,
        email=one(claims, provider.claim_email),
        full_name=one(claims, provider.claim_name),
        groups=many(claims, provider.claim_groups),
    )


def forget() -> None:
    """Read the discovery documents again."""
    _known.at.clear()


async def reachable(provider: SsoProviderDTO) -> str:
    """Whether the issuer answers as it should; says how many keys it signs with."""
    forget()
    there = await discover(provider.issuer, provider.ca_pem)
    published = await _call(there.keys, provider.ca_pem)
    try:
        keys = await asyncio.to_thread(lambda: jwt.PyJWKSet.from_dict(published).keys)
    except (jwt.PyJWTError, TypeError, AttributeError) as exc:
        raise SsoError("The issuer publishes no keys PAMX can use") from exc
    return f"{provider.issuer} answers and publishes {len(keys)} keys"
