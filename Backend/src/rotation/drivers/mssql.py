"""Microsoft SQL Server logins (SQL authentication) over TLS, certificate pinned (ROTATION.md).

An account changes itself with ``ALTER LOGIN ... OLD_PASSWORD``, which needs no right; a
reconcile account needs ALTER ANY LOGIN, and CONTROL SERVER for a sysadmin. A Windows login
is refused: its password is changed in Active Directory or on its own machine.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytds
from OpenSSL import SSL, crypto

from src.core.enums import Platform
from src.rotation.drivers.base import (
    AccountRef,
    Credential,
    DriverContext,
    DriverError,
    FoundAccount,
    Outcome,
    StepResult,
    TargetRef,
)
from src.rotation.drivers.pinned_tls import PinnedTlsDriver, TlsSession
from src.transport import tds_tls

# pytds logs the start of every statement, and here that includes the new password.
logging.getLogger("pytds").setLevel(logging.CRITICAL)

_BAD_LOGIN = 18456
# The server says these only when the password itself was right, except for a lockout.
_WHY_NOT = {
    18470: "is disabled",
    18486: "is locked out",
    18487: "has an expired password; reset it through a reconcile account",
    18488: "must change its password first; reset it through a reconcile account",
}
_INVALID = {9: "certificate is not yet valid", 10: "certificate has expired"}
_NO_RIGHT = (15151, 15247, 229)


class _Pin(str):
    """The pinned certificate, passed where pytds expects the name of a file of authorities."""

    __slots__ = ("refused",)


def _context(pin: _Pin) -> SSL.Context:
    """Trust exactly the pinned certificate, and only while it is valid."""
    pinned = crypto.load_certificate(crypto.FILETYPE_PEM, pin.encode())
    expected = pinned.digest("sha256")

    def check(_conn, cert, error: int, depth: int, ok: int) -> bool:
        good = bool(ok) and (depth > 0 or cert.digest("sha256") == expected)
        if not good and pin.refused is None:
            pin.refused = _INVALID.get(error, "it is not the pinned one")
        return good

    context = SSL.Context(SSL.TLS_CLIENT_METHOD)
    context.set_min_proto_version(SSL.TLS1_2_VERSION)
    context.set_max_proto_version(SSL.TLS1_2_VERSION)
    context.set_verify(SSL.VERIFY_PEER, check)
    store = context.get_cert_store()
    store.add_cert(pinned)
    store.set_flags(crypto.X509StoreFlags.PARTIAL_CHAIN)
    return context


pytds.tls.create_context = _context


def _name(text: str) -> str:
    return "[" + text.replace("]", "]]") + "]"


def _quote(text: str) -> str:
    return "N'" + text.replace("'", "''") + "'"


class _AsyncConnection:
    """pytds is blocking: every call runs on a thread, bounded by socket timeouts."""

    def __init__(self, raw: Any) -> None:
        self._raw = raw

    async def run(self, sql: str) -> list[tuple[Any, ...]]:
        def _run() -> list[tuple[Any, ...]]:
            with self._raw.cursor() as cursor:
                cursor.execute(sql)
                return list(cursor.fetchall()) if cursor.description else []

        return await asyncio.to_thread(_run)

    async def close(self) -> None:
        await asyncio.to_thread(self._raw.close)


_LOST = (OSError, EOFError, SSL.Error, pytds.InterfaceError)


def _text(exc: BaseException) -> str:
    return (str(getattr(exc, "text", "") or exc) or type(exc).__name__)[:300]


class MssqlDriver(PinnedTlsDriver):
    platform = Platform.MSSQL

    async def fetch_certificate(self, host: str, port: int, wait_seconds: float) -> tuple[str, str]:
        return await tds_tls.fetch_certificate(host, port, wait_seconds)

    async def connect(self, target: TargetRef, login: Credential, ctx: DriverContext) -> TlsSession:
        self.require_pin(target)
        ctx.transcript.add_secret(login.secret)
        pin = _Pin(target.pinned_tls_pem)
        pin.refused = None

        def _connect() -> Any:
            return pytds.connect(
                dsn=target.address,
                port=target.port,
                # Named, so that a login whose own default database is gone still works.
                database="master",
                user=login.username,
                password=login.secret,
                cafile=pin,
                validate_host=False,  # identity is the pinned certificate, not a host name
                autocommit=True,
                appname="PAMX",
                login_timeout=ctx.connect_timeout,
                timeout=ctx.command_timeout,
                disable_connect_retry=True,
            )

        try:
            raw = await asyncio.to_thread(_connect)
        except (pytds.Error, *_LOST) as exc:
            if pin.refused:
                raise await self.certificate_refused(target, ctx, pin.refused) from exc
            if "not supported by server" in str(exc):
                raise self.no_tls(target) from exc
            number, outcome = getattr(exc, "msg_no", 0), Outcome.REJECTED_BY_DEVICE
            detail = f"{target.name}: {_text(exc)}"
            if number == _BAD_LOGIN:
                outcome = Outcome.AUTH_FAILED
                detail = f"{target.name} refused the login for {login.username}"
            elif number in _WHY_NOT:
                detail = f"{login.username} {_WHY_NOT[number]}"
            elif isinstance(exc, _LOST):
                outcome = Outcome.UNREACHABLE
            raise DriverError(self.result(ctx, outcome, detail)) from exc
        ctx.transcript.write(
            f"[{target.name}:{target.port}, pinned certificate verified, "
            f"logged in as {login.username}]\n"
        )
        return TlsSession(login, _AsyncConnection(raw))

    async def verify(
        self, target: TargetRef, account: AccountRef, secret: str, ctx: DriverContext
    ) -> StepResult:
        try:
            session = await self.connect(target, Credential(account.username, secret), ctx)
        except DriverError as exc:
            return exc.result
        await session.close()
        return self.result(ctx, Outcome.OK, f"logged in as {account.username} over TLS")

    async def change(
        self,
        session: TlsSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        return await self._set(session, account, current, new, ctx)

    async def reconcile(
        self, session: TlsSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        return await self._set(session, account, None, new, ctx)

    async def _set(
        self,
        session: TlsSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        for secret in (current or "", new):
            ctx.transcript.add_secret(secret)
        conn: _AsyncConnection = session.conn
        who = session.login.username
        try:
            rows = await conn.run(
                "SELECT CAST(type AS nvarchar(5)) FROM sys.server_principals "  # noqa: S608 - quoted
                f"WHERE name = {_quote(account.username)}"
            )
        except _LOST as exc:
            return self.result(ctx, Outcome.UNREACHABLE, f"connection lost: {_text(exc)}")
        except pytds.Error as exc:
            detail = f"{who} may not look up the login: {_text(exc)}"
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)
        kind = str(rows[0][0]).strip() if rows else None
        if kind != "S":
            why = (
                f"there is no login {account.username}, or {who} may not see it"
                if kind is None
                else f"{account.username} is not a SQL login; change its password in Windows or "
                "Active Directory"
            )
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, f"{why}. Nothing was changed.")

        sql = f"ALTER LOGIN {_name(account.username)} WITH PASSWORD = "
        ctx.transcript.write(f"{sql}****\n")
        sql += _quote(new)
        if current is not None:
            sql += f" OLD_PASSWORD = {_quote(current)}"
        try:
            await conn.run(sql)
        except _LOST as exc:
            return self.result(ctx, Outcome.AMBIGUOUS, f"no answer to the change: {_text(exc)}")
        except pytds.Error as exc:
            text = _text(exc)
            if getattr(exc, "msg_no", 0) in _NO_RIGHT:
                text = f"{who} may not change {account.username}: {text}"
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, f"the server refused: {text}")
        return self.result(ctx, Outcome.OK, "password changed over TLS")

    async def list_accounts(self, session: TlsSession, ctx: DriverContext) -> list[FoundAccount]:
        conn: _AsyncConnection = session.conn
        try:
            rows = await conn.run(
                "SELECT name, CAST(IS_SRVROLEMEMBER('sysadmin', name) AS nvarchar(1)) "
                "FROM sys.sql_logins WHERE is_disabled = 0 AND name NOT LIKE '##%' ORDER BY name"
            )
        except (pytds.Error, *_LOST) as exc:
            detail = f"{session.login.username} may not list the logins: {_text(exc)}"
            raise DriverError(self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)) from exc
        return [FoundAccount(str(name), privileged=admin == "1") for name, admin in rows]
