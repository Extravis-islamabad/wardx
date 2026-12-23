"""MySQL (5.7.6 and later) and MariaDB accounts over TLS, certificate pinned (ROTATION.md).

MySQL: ``ALTER USER``; MariaDB: ``SET PASSWORD``. Both keep the account's authentication
plugin. An account here is a user name and a host: PAMX changes its own login, or, through
a reconcile account, a name that exists for exactly one host.
"""

from __future__ import annotations

import asyncio
import ssl
from typing import Any

import pymysql
from pymysql.constants import CLIENT, CR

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
from src.transport import db_tls
from src.transport.routeros_api import pinned_context

_BAD_LOGIN = 1045
_TOO_MANY = (1040, 1203, 1226)
_NOT_ALLOWED = (1044, 1142, 1227, 1410)
_NEEDS_CURRENT = 3892
_LOST = (CR.CR_SERVER_GONE_ERROR, CR.CR_SERVER_LOST, CR.CR_CONN_HOST_ERROR, 0)


class _NoTls(Exception):
    pass


class _TlsConnection(pymysql.connections.Connection):
    """PyMySQL goes on in the clear when a server says it has no TLS. This never does."""

    def _request_authentication(self) -> None:
        if not (self.ssl and self.server_capabilities & CLIENT.SSL):
            raise _NoTls
        super()._request_authentication()


class _AsyncConnection:
    """PyMySQL is blocking: every call runs on a thread, bounded by socket timeouts."""

    def __init__(self, raw: _TlsConnection) -> None:
        self._raw = raw

    async def run(self, sql: str, args: tuple = ()) -> list[tuple[Any, ...]]:
        def _run() -> list[tuple[Any, ...]]:
            with self._raw.cursor() as cursor:
                cursor.execute(sql, args or None)
                return list(cursor.fetchall())

        return await asyncio.to_thread(_run)

    async def close(self) -> None:
        await asyncio.to_thread(self._raw.close)


def _code(exc: pymysql.MySQLError) -> int:
    return exc.args[0] if exc.args and isinstance(exc.args[0], int) else 0


def _text(exc: pymysql.MySQLError) -> str:
    return str(exc.args[1]) if len(exc.args) > 1 else str(exc)


class MysqlDriver(PinnedTlsDriver):
    platform = Platform.MYSQL
    preface = staticmethod(db_tls.mysql_preface)

    async def connect(self, target: TargetRef, login: Credential, ctx: DriverContext) -> TlsSession:
        self.require_pin(target)
        ctx.transcript.add_secret(login.secret)
        context = pinned_context(target.pinned_tls_pem)

        def _connect() -> _TlsConnection:
            return _TlsConnection(
                host=target.address,
                port=target.port,
                user=login.username,
                password=login.secret.encode(),
                ssl=context,
                autocommit=True,
                charset="utf8mb4",
                connect_timeout=max(1, int(ctx.connect_timeout)),
                read_timeout=ctx.command_timeout,
                write_timeout=ctx.command_timeout,
            )

        try:
            raw = await asyncio.to_thread(_connect)
        except _NoTls as exc:
            raise self.no_tls(target) from exc
        except RuntimeError as exc:  # a login method PyMySQL has no code for (ed25519)
            detail = f"{target.name}: {login.username} uses a login method PAMX lacks ({exc})"
            raise DriverError(self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)) from exc
        except pymysql.MySQLError as exc:
            cause = getattr(exc, "original_exception", None)
            if isinstance(cause, ssl.SSLCertVerificationError):
                raise await self.certificate_refused(target, ctx, cause.verify_message) from exc
            code, detail = _code(exc), f"{target.name}: {_text(exc)}"
            if code == _BAD_LOGIN:
                outcome = Outcome.AUTH_FAILED
                detail = f"{target.name} refused the login for {login.username}"
            elif code in _LOST or code in _TOO_MANY:
                outcome = Outcome.UNREACHABLE
            else:  # e.g. this host is not allowed, the account is locked, the password expired
                outcome = Outcome.REJECTED_BY_DEVICE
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
        if current is None:
            return await self.reconcile(session, account, new, ctx)
        ctx.transcript.add_secret(current)
        return await self._set(session, account, new, ctx, current=current)

    async def reconcile(
        self, session: TlsSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        return await self._set(session, account, new, ctx, current=None)

    async def _set(
        self,
        session: TlsSession,
        account: AccountRef,
        new: str,
        ctx: DriverContext,
        *,
        current: str | None,
    ) -> StepResult:
        """``current``: the session is the account's own, and this is its password."""
        ctx.transcript.add_secret(new)
        conn: _AsyncConnection = session.conn
        whom: tuple[str, ...] = ()
        try:
            ((version, read_only),) = await conn.run("SELECT VERSION(), @@global.read_only")
            if read_only:
                return self._unchanged(
                    ctx, "this server is a read-only replica; point the target at the primary"
                )
            if current is None:
                rows = await conn.run(
                    "SELECT Host FROM mysql.user WHERE User = %s", (account.username,)
                )
                if len(rows) != 1:
                    hosts = ", ".join(str(r[0]) for r in rows)
                    return self._unchanged(
                        ctx,
                        f"{account.username} exists for {len(rows)} hosts ({hosts}); PAMX "
                        "changes a name that exists for exactly one"
                        if rows
                        else f"there is no user {account.username}",
                    )
                whom = (account.username, str(rows[0][0]))
        except pymysql.MySQLError as exc:
            if _code(exc) in _LOST:
                return self.result(ctx, Outcome.UNREACHABLE, f"connection lost: {_text(exc)}")
            detail = f"{session.login.username} may not look up the account: {_text(exc)}"
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)

        if "mariadb" in str(version).lower():
            sql = "SET PASSWORD FOR %s@%s = PASSWORD(%s)" if whom else "SET PASSWORD = PASSWORD(%s)"
        else:
            sql = f"ALTER USER {'%s@%s' if whom else 'USER()'} IDENTIFIED BY %s"
        ctx.transcript.write(sql % (*(f"'{w}'" for w in whom), "****") + "\n")
        try:
            try:
                await conn.run(sql, (*whom, new))
            except pymysql.MySQLError as exc:
                if _code(exc) != _NEEDS_CURRENT or current is None:
                    raise
                ctx.transcript.write("[the server asks for the current password too]\n")
                await conn.run(f"{sql} REPLACE %s", (new, current))
        except pymysql.MySQLError as exc:
            code, text = _code(exc), _text(exc)
            if code in _LOST:
                return self.result(ctx, Outcome.AMBIGUOUS, f"no answer to the change: {text}")
            if code in _NOT_ALLOWED:
                text = f"{session.login.username} may not change {account.username}: {text}"
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, f"the server refused: {text}")
        return self.result(ctx, Outcome.OK, "password changed over TLS")

    def _unchanged(self, ctx: DriverContext, why: str) -> StepResult:
        return self.result(ctx, Outcome.REJECTED_BY_DEVICE, f"{why}. Nothing was changed.")

    async def list_accounts(self, session: TlsSession, ctx: DriverContext) -> list[FoundAccount]:
        conn: _AsyncConnection = session.conn
        try:
            ((version,),) = await conn.run("SELECT VERSION()")
            # Roles share the table: MariaDB marks them, MySQL keeps them locked.
            login = "is_role = 'N'" if "mariadb" in str(version).lower() else "account_locked = 'N'"
            rows = await conn.run(
                "SELECT User, Host, Super_priv FROM mysql.user "  # noqa: S608 - fixed text
                f"WHERE User <> '' AND {login} ORDER BY User, Host"
            )
        except pymysql.MySQLError as exc:
            detail = f"{session.login.username} may not list the users: {_text(exc)}"
            raise DriverError(self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)) from exc
        users: dict[str, list[tuple[str, bool]]] = {}
        for user, host, is_super in rows:
            users.setdefault(str(user), []).append((str(host), is_super == "Y"))
        return [
            FoundAccount(
                user,
                privileged=any(is_super for _, is_super in where),
                detail="from " + ", ".join(host for host, _ in where),
            )
            for user, where in users.items()
            if user != "mariadb.sys"
        ]
