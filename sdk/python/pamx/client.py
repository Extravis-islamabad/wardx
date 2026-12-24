"""The PAMX client: signs in as an application and fetches credentials.

Credentials stay in memory only, for as long as their folder in PAMX allows. PAMX's certificate
is always checked, and nothing here writes a secret to a log or an error message.
"""

from __future__ import annotations

import json
import random
import ssl
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, urlsplit

TIMEOUT = 10.0
_TRIES = 3
# A token is given back this long before it ends, so that it does not end on the way.
_MARGIN = 20.0
_LOCAL = ("localhost", "127.0.0.1", "::1")


class PamxError(Exception):
    """Anything that went wrong; the message holds no secrets."""


class ConfigError(PamxError):
    """The client is not set up right."""


class Unreachable(PamxError):
    """PAMX did not answer, or not like PAMX."""


class Refused(PamxError):
    """PAMX said no. ``code`` is stable, the message is not."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(f"{message} ({code})")
        self.status = status
        self.code = code


@dataclass(frozen=True)
class Credential:
    account_id: str
    username: str
    kind: str
    target: str
    address: str
    # Changes whenever PAMX changes the credential.
    version_id: str
    # What it consists of: password, private_key, token, or the parts of an SNMP login.
    secret: dict[str, str] = field(repr=False)
    max_cache_seconds: int = 0

    def value(self, name: str | None = None) -> str:
        """One part of the secret; without a name, the one that matters."""
        names = (name,) if name else ("password", "private_key", "token", "community")
        for n in names:
            if n in self.secret:
                return self.secret[n]
        parts = ", ".join(sorted(self.secret))
        raise ConfigError(f"This credential has no {name or 'single value'}, only: {parts}")

    @property
    def password(self) -> str:
        return self.value("password")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect would take the token or the client secret to another server."""

    def redirect_request(self, *_args: Any, **_kw: Any) -> None:
        return None


class Client:
    """Safe to share between threads. Make one and keep it, so that tokens are reused."""

    def __init__(
        self,
        url: str,
        client_id: str,
        client_secret: str,
        *,
        ca_file: str | None = None,
        timeout: float = TIMEOUT,
    ) -> None:
        parts = urlsplit(url)
        local = parts.scheme == "http" and parts.hostname in _LOCAL
        if not parts.hostname or not (parts.scheme == "https" or local):
            raise ConfigError("The address of PAMX has to start with https://")
        if not client_id or not client_secret:
            raise ConfigError("A client ID and a client secret are needed")
        self._base = f"{parts.scheme}://{parts.netloc}{parts.path.rstrip('/')}/api/v1/provider"
        self._login = {"client_id": client_id, "client_secret": client_secret}
        self._timeout = timeout
        handlers: list[Any] = [_NoRedirect()]
        if not local:
            try:
                context = ssl.create_default_context(cafile=ca_file)
            except (OSError, ssl.SSLError) as exc:
                raise ConfigError(f"The CA file cannot be used: {ca_file}") from exc
            handlers.append(urllib.request.HTTPSHandler(context=context))
        self._open = urllib.request.build_opener(*handlers).open
        self._lock = threading.Lock()
        self._token: str | None = None
        self._token_ends = 0.0
        self._kept: dict[tuple[str, ...], tuple[Credential, float]] = {}

    @classmethod
    def from_env(cls) -> Client:
        """From PAMX_URL, PAMX_CLIENT_ID and PAMX_CLIENT_SECRET (and PAMX_CA_FILE); what is not
        there comes from what ``pamx init`` saved."""
        from pamx.settings import load

        return cls(**load())

    def __repr__(self) -> str:
        return f"Client({self._base!r}, {self._login['client_id']!r})"

    # ── Credentials ──

    def get(
        self,
        target: str,
        *,
        username: str | None = None,
        kind: str = "ssh",
        by: str = "name",
        purpose: str = "other",
        fresh: bool = False,
    ) -> Credential:
        """The credential of an account on a target.

        ``by`` says what ``target`` is: its ``name``, ``address`` or ``external_ref``. ``kind``
        is ``ssh`` (any password or SSH key), ``api``, ``enable`` or ``snmp``. ``username`` is
        needed when several accounts match. ``fresh`` leaves out what is kept in memory: use it
        once when the system behind it refuses a login, because the password may just have been
        changed.
        """
        if by not in ("name", "address", "external_ref"):
            raise ConfigError("by has to be name, address or external_ref")
        body: dict[str, Any] = {"target": {by: target}, "kind": kind, "purpose": purpose}
        if username:
            body["username"] = username
        key = (by, target.lower(), kind, username or "")
        return self._fetch(key, "/credentials/fetch", body, fresh)

    def get_account(
        self, account_id: str, *, purpose: str = "other", fresh: bool = False
    ) -> Credential:
        """The credential of an account by its ID in PAMX."""
        path = f"/credentials/{quote(account_id, safe='')}/fetch"
        return self._fetch(("id", account_id), path, {"purpose": purpose}, fresh)

    def check(self) -> None:
        """Signs in, to see that the address, the certificate and the secret are right."""
        with self._lock:
            self._token = None
        self._signed_in()

    def forget(self) -> None:
        """Drops what is kept in memory."""
        with self._lock:
            self._kept.clear()
            self._token = None

    def _fetch(
        self, key: tuple[str, ...], path: str, body: dict[str, Any], fresh: bool
    ) -> Credential:
        with self._lock:
            kept = self._kept.pop(key, None) if fresh else self._kept.get(key)
        if kept and not fresh and kept[1] > time.monotonic():
            return kept[0]
        asked = time.monotonic()
        try:
            data = self._call(path, body, self._signed_in())
        except Refused as exc:
            if exc.code != "invalid_token":
                raise
            with self._lock:
                self._token = None
            data = self._call(path, body, self._signed_in())
        try:
            found = Credential(
                account_id=data["account_id"],
                username=data["username"],
                kind=data["kind"],
                target=data["target"]["name"],
                address=data["target"]["address"],
                version_id=data["version_id"],
                secret=dict(data["secret"]),
                max_cache_seconds=int(data["max_cache_seconds"]),
            )
        except (KeyError, TypeError, ValueError):
            raise Unreachable("PAMX sent an answer this version does not understand") from None
        with self._lock:
            if found.max_cache_seconds > 0:
                self._kept[key] = (found, asked + found.max_cache_seconds)
            else:
                self._kept.pop(key, None)
        return found

    # ── Talking to PAMX ──

    def _signed_in(self) -> str:
        with self._lock:
            if self._token and time.monotonic() < self._token_ends:
                return self._token
            asked = time.monotonic()
            data = self._call("/token", self._login, None)
            try:
                self._token = str(data["access_token"])
                lasts = float(data["expires_in"])
            except (KeyError, TypeError, ValueError):
                raise Unreachable("PAMX sent an answer this version does not understand") from None
            self._token_ends = asked + max(lasts - _MARGIN, lasts / 2)
            return self._token

    def _call(self, path: str, body: dict[str, Any], token: str | None) -> dict[str, Any]:
        for left in range(_TRIES - 1, -1, -1):
            try:
                return self._once(path, body, token)
            except Refused as exc:
                # Not there or not allowed does not change by asking again.
                if left == 0 or not (exc.status == 429 or exc.status >= 500):
                    raise
                wait = getattr(exc, "retry_after", 0)
                if wait > self._timeout:
                    raise
            except Unreachable as exc:
                if left == 0 or not getattr(exc, "again", False):
                    raise
                wait = 0
            time.sleep(max(wait, 0.3 * 2 ** (_TRIES - 1 - left)) + random.random() * 0.3)
        raise AssertionError  # pragma: no cover

    def _once(self, path: str, body: dict[str, Any], token: str | None) -> dict[str, Any]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        request = urllib.request.Request(
            self._base + path, json.dumps(body).encode(), headers, method="POST"
        )
        try:
            with self._open(request, timeout=self._timeout) as answer:
                raw = answer.read()
        except urllib.error.HTTPError as exc:
            raise self._refusal(exc) from None
        except (urllib.error.URLError, OSError) as exc:
            why = getattr(exc, "reason", exc)
            if isinstance(why, ssl.SSLCertVerificationError):
                raise ConfigError(
                    f"The certificate of PAMX is not trusted: {why.verify_message}. "
                    "Give its CA with ca_file."
                ) from None
            failed = Unreachable(f"PAMX cannot be reached: {why}")
            failed.again = True  # type: ignore[attr-defined]
            raise failed from None
        try:
            data = json.loads(raw)["data"]
        except (ValueError, KeyError, TypeError):
            data = None
        if not isinstance(data, dict):
            raise Unreachable("This address does not answer like PAMX")
        return data

    @staticmethod
    def _refusal(exc: urllib.error.HTTPError) -> PamxError:
        try:
            error = json.loads(exc.read())["error"]
            refused = Refused(exc.code, str(error["code"]), str(error["message"]))
        except (ValueError, KeyError, TypeError, OSError):
            if exc.code < 500:
                return Unreachable(f"This address does not answer like PAMX (HTTP {exc.code})")
            refused = Refused(exc.code, "unavailable", f"PAMX answered HTTP {exc.code}")
        after = exc.headers.get("Retry-After", "")
        refused.retry_after = int(after) if after.isdigit() else 0  # type: ignore[attr-defined]
        return refused
