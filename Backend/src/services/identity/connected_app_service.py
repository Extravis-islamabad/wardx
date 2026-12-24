"""Connecting an app to PAMX: the browser extension, the desktop client (CONNECTED_APPS.md).

1. The app makes a secret, keeps it, and opens the console's "Connect" page with its hash and the
   address it wants the answer at.
2. The person, signed in there as always, agrees. PAMX gives the page a code that works once,
   within a minute, and the page hands it to that address.
3. The app trades code and secret for tokens of its own.

So the app never sees a password, and works the same with MFA and single sign-on. Its tokens reach
only what that kind of app needs (core/app_scope.py).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import uuid
from dataclasses import replace
from datetime import timedelta

from src.contracts.dto.identity.connected_app_dto import ConnectedAppDTO
from src.contracts.dto.identity.token_dto import TokenPairDTO
from src.core.app_scope import AppKind
from src.core.context import Actor, SignIn
from src.errors.exceptions import AppError, NotFoundError, UnauthorizedError
from src.models import utcnow
from src.repositories.identity.connected_app_repository import ConnectedAppRepository
from src.repositories.identity.user_repository import UserRepository
from src.services.audit.audit_service import AuditService
from src.services.identity.auth_service import AuthService
from src.services.identity.sso_service import named

_LASTS = timedelta(minutes=1)
_OVER = "This connection is over. Connect the app again."
# Only the app itself hears what is sent there: Chrome and Edge, Firefox, this computer.
_EXTENSION = re.compile(r"https://([a-p]{32})\.chromiumapp\.org/[\w-]*")
_FIREFOX = re.compile(r"https://([0-9a-f]{40})\.extensions\.allizom\.org/[\w-]*")
_LOOPBACK = re.compile(r"http://127\.0\.0\.1:\d{4,5}/[\w-]*")


class UnknownApp(AppError):
    status_code = 422
    code = "unknown_app"


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


class ConnectedAppService:
    def __init__(
        self,
        apps: ConnectedAppRepository,
        users: UserRepository,
        auth: AuthService,
        audit: AuditService,
        extension_ids: list[str],
    ) -> None:
        self._apps = apps
        self._users = users
        self._auth = auth
        self._audit = audit
        self._extension_ids = extension_ids

    def _check_address(self, kind: str, redirect: str) -> None:
        if kind == AppKind.DESKTOP:
            good = _LOOPBACK.fullmatch(redirect) is not None
        else:
            found = _EXTENSION.fullmatch(redirect) or _FIREFOX.fullmatch(redirect)
            good = found is not None and found[1] in self._extension_ids
        if not good:
            raise UnknownApp("PAMX does not know this app, so it cannot be connected")

    async def connect(
        self, actor: Actor, *, kind: str, name: str, challenge: str, redirect: str
    ) -> str:
        """The code for the app, after the person agreed."""
        self._check_address(kind, redirect)
        user = await self._users.get(actor.id)
        code = named(secrets.token_urlsafe(32))
        app_id = await self._apps.add(
            {
                "user_id": actor.id,
                "kind": kind,
                "name": name,
                "token_version": user.token_version,
                "mfa_proven": actor.sign_in.mfa_proven,
                "ends_at": actor.sign_in.ends,
                "code_hash": _hash(code),
                "challenge": challenge,
                "code_expires_at": utcnow() + _LASTS,
                "last_ip": actor.source_ip,
            }
        )
        await self._record(actor, "auth.app_connect", app_id, kind, name)
        await self._apps.commit()
        return code

    async def collect(self, code: str, verifier: str, source_ip: str | None) -> TokenPairDTO:
        app = await self._apps.collect(_hash(code))
        await self._apps.commit()  # used up, whatever comes of it
        if app is None or not hmac.compare_digest(app.challenge or "", _challenge(verifier)):
            if app is not None:
                await self._apps.end(app.id)
                await self._apps.commit()
            raise UnauthorizedError(_OVER)
        user = await self._users.get(app.user_id)
        if user is None or not user.is_active or user.token_version != app.token_version:
            raise UnauthorizedError(_OVER)
        await self._auth.check_address(user, source_ip)
        sign_in = SignIn(app.mfa_proven, app.ends_at, app.id, app.kind)
        return self._auth.issue_tokens(replace(user, sign_in=sign_in))

    async def mine(self, actor: Actor) -> list[ConnectedAppDTO]:
        user = await self._users.get(actor.id)
        return await self._apps.of_user(actor.id, user.token_version)

    async def disconnect(self, actor: Actor, app_id: uuid.UUID | None) -> None:
        """One of the person's own; None: the app that asks."""
        app = await self._apps.live(app_id or actor.sign_in.app_id or uuid.UUID(int=0))
        if app is None or app.user_id != actor.id:
            raise NotFoundError("App not found")
        await self._apps.end(app.id)
        await self._record(actor, "auth.app_disconnect", app.id, app.kind, app.name)
        await self._apps.commit()

    async def _record(
        self, actor: Actor, action: str, app_id: uuid.UUID, kind: str, name: str
    ) -> None:
        await self._audit.record(
            actor,
            action,
            object_type="connected_app",
            object_id=app_id,
            details={"kind": kind, "name": name},
        )
