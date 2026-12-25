"""Password hashing (argon2id; PBKDF2 in FIPS mode) and JWT access / refresh tokens."""

from __future__ import annotations

import hashlib
import hmac
import os
import uuid
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Literal

import jwt
from anyio import to_thread
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from src.core import fips
from src.core.context import SignIn
from src.errors.exceptions import UnauthorizedError

# "mfa": proves the password step only; exchanged for real tokens with a valid code. Its "more"
# is where a RADIUS challenge is at.
TokenType = Literal["access", "refresh", "mfa"]
_ALGORITHM = "HS256"
_ISSUER = "wardx"

_hasher = PasswordHasher()
_PBKDF2 = "$pbkdf2-sha256$"
_ROUNDS = 600_000


def _pbkdf2(password: str, salt: bytes, rounds: int) -> str:
    key = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    return f"{_PBKDF2}{rounds}${salt.hex()}${key.hex()}"


def _hash(password: str) -> str:
    if fips.enabled():
        return _pbkdf2(password, os.urandom(16), _ROUNDS)
    return _hasher.hash(password)


async def hash_password(password: str) -> str:
    # Deliberately slow; keep it off the event loop.
    return await to_thread.run_sync(_hash, password)


def _verify(password_hash: str, password: str) -> bool:
    """Both kinds, whatever the mode: a hash of the other is replaced at the next sign-in."""
    if password_hash.startswith(_PBKDF2):
        rounds, salt, _ = password_hash.removeprefix(_PBKDF2).split("$")
        again = _pbkdf2(password, bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(again, password_hash)
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False


async def verify_password(password_hash: str, password: str) -> bool:
    return await to_thread.run_sync(_verify, password_hash, password)


@lru_cache
def _dummy_hash() -> str:
    return _hash(uuid.uuid4().hex)


async def burn_password_check(password: str) -> None:
    """Spend the same time as a real check, so unknown usernames are not revealed by timing."""
    await verify_password(_dummy_hash(), password)


def needs_rehash(password_hash: str) -> bool:
    if fips.enabled():
        return not password_hash.startswith(f"{_PBKDF2}{_ROUNDS}$")
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def create_token(
    *,
    secret: str,
    user_id: uuid.UUID,
    token_version: int,
    token_type: TokenType,
    ttl: timedelta,
    tenant_id: uuid.UUID | None = None,
    sign_in: SignIn = SignIn(),
    more: str | None = None,
) -> str:
    now = datetime.now(UTC)
    payload = {
        "iss": _ISSUER,
        "sub": str(user_id),
        "tv": token_version,
        "typ": token_type,
        "iat": now,
        "exp": min(now + ttl, sign_in.ends) if sign_in.ends else now + ttl,
        "jti": uuid.uuid4().hex,
    }
    if tenant_id is not None:
        payload["tid"] = str(tenant_id)
    if sign_in.mfa_proven:
        payload["mfa"] = True
    if more is not None:
        payload["more"] = more
    if sign_in.ends:
        payload["end"] = int(sign_in.ends.timestamp())
    if sign_in.app_id:
        payload["app"], payload["knd"] = str(sign_in.app_id), sign_in.app_kind
    return jwt.encode(payload, secret, algorithm=_ALGORITHM)


def sign_in_of(claims: dict) -> SignIn:
    ends, app = claims.get("end"), claims.get("app")
    return SignIn(
        mfa_proven=claims.get("mfa") is True,
        ends=datetime.fromtimestamp(ends, UTC) if ends else None,
        app_id=uuid.UUID(app) if app else None,
        app_kind=claims.get("knd"),
    )


def decode_token(token: str, *, secret: str, expected_type: TokenType) -> dict:
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[_ALGORITHM],
            issuer=_ISSUER,
            options={"require": ["exp", "iat", "sub", "typ", "tv"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Token expired") from exc
    except jwt.PyJWTError as exc:
        raise UnauthorizedError("Invalid token") from exc
    if claims.get("typ") != expected_type:
        raise UnauthorizedError("Invalid token type")
    return claims


# ── Application identity tokens (docs/phase1/CREDENTIAL_PROVIDER.md §2) ──

APP_TOKEN_TYPE = "app"
APP_TOKEN_AUDIENCE = "wardx-credential-provider"


def _app_token_key(secret: str) -> bytes:
    """A key of its own, derived from the JWT secret, so an app token can never verify as a
    user token or the other way round, even before the type and audience checks."""
    return hmac.new(secret.encode(), b"wardx-app-token-v1", hashlib.sha256).digest()


def create_app_token(
    *,
    secret: str,
    app_id: uuid.UUID,
    token_version: int,
    secret_id: uuid.UUID,
    ttl: timedelta,
    tenant_id: uuid.UUID | None = None,
) -> str:
    now = datetime.now(UTC)
    payload = {
        "iss": _ISSUER,
        "aud": APP_TOKEN_AUDIENCE,
        "sub": str(app_id),
        "tv": token_version,
        "typ": APP_TOKEN_TYPE,
        # The client secret it was issued for: revoking that secret kills the token.
        "sid": str(secret_id),
        "iat": now,
        "exp": now + ttl,
        "jti": uuid.uuid4().hex,
    }
    if tenant_id is not None:
        payload["tid"] = str(tenant_id)
    return jwt.encode(payload, _app_token_key(secret), algorithm=_ALGORITHM)


def decode_app_token(token: str, *, secret: str) -> dict:
    """The claims of a valid app token; ``ValueError`` for anything else (never says why
    to the caller: the provider answers ``invalid_token`` whatever the reason)."""
    try:
        claims = jwt.decode(
            token,
            _app_token_key(secret),
            algorithms=[_ALGORITHM],
            issuer=_ISSUER,
            audience=APP_TOKEN_AUDIENCE,
            options={"require": ["exp", "iat", "sub", "typ", "tv", "sid", "jti", "aud"]},
        )
    except jwt.PyJWTError as exc:
        raise ValueError("invalid app token") from exc
    if claims.get("typ") != APP_TOKEN_TYPE:
        raise ValueError("invalid app token type")
    return claims


def token_tenant(token: str, *, secret: str, app: bool = False) -> uuid.UUID | None:
    """The company a token was issued in, so the right database can check the rest of it.
    The signature is verified here; expiry and type are left to that check. None: no company
    named (the default one), or not our token at all."""
    try:
        claims = jwt.decode(
            token,
            _app_token_key(secret) if app else secret,
            algorithms=[_ALGORITHM],
            issuer=_ISSUER,
            options={"verify_exp": False, "verify_aud": False},
        )
        return uuid.UUID(claims["tid"])
    except (jwt.PyJWTError, KeyError, ValueError, TypeError, AttributeError):
        return None
