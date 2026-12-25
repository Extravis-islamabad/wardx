"""PostgreSQL roles (ROTATION.md): ``ALTER ROLE ... PASSWORD`` over TLS, certificate pinned.

The new password never leaves PAMX in the clear: the driver sends the hash the server would
store (SCRAM-SHA-256, or MD5 on a server still set to it), so it cannot end up in the
server's statement log either.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import ssl

import asyncpg

from src.core import fips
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

_SCRAM_ROUNDS = 4096
# The login worked, but this database is missing or closed to the role.
_AFTER_LOGIN = (asyncpg.InvalidCatalogNameError, asyncpg.InsufficientPrivilegeError)


def scram_verifier(password: str, salt: bytes | None = None) -> str:
    """What PostgreSQL stores for a password (RFC 5803). Generated passwords are plain
    ASCII, so no further normalisation (SASLprep) applies."""
    salt = salt or secrets.token_bytes(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, _SCRAM_ROUNDS)
    client_key = hmac.digest(salted, b"Client Key", "sha256")
    server_key = hmac.digest(salted, b"Server Key", "sha256")
    salt64, stored64, server64 = (
        base64.b64encode(part).decode()
        for part in (salt, hashlib.sha256(client_key).digest(), server_key)
    )
    return f"SCRAM-SHA-256${_SCRAM_ROUNDS}:{salt64}${stored64}:{server64}"


def _md5(password: str, username: str) -> str:
    return "md5" + hashlib.md5((password + username).encode()).hexdigest()  # noqa: S324


def _identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


class PostgresqlDriver(PinnedTlsDriver):
    platform = Platform.POSTGRESQL
    preface = staticmethod(db_tls.postgresql_preface)

    async def _open(
        self, target: TargetRef, username: str, secret: str, ctx: DriverContext, database: str
    ) -> asyncpg.Connection:
        """One login to one database. Raises DriverError, or one of ``_AFTER_LOGIN``."""
        try:
            conn = await asyncpg.connect(
                host=target.address,
                port=target.port,
                user=username,
                password=secret,
                database=database,
                ssl=pinned_context(target.pinned_tls_pem),
                timeout=ctx.connect_timeout,
                command_timeout=ctx.command_timeout,
                server_settings={"application_name": "pamx"},
            )
        except _AFTER_LOGIN:
            raise
        except ssl.SSLCertVerificationError as exc:
            raise await self.certificate_refused(target, ctx, exc.verify_message) from exc
        except asyncpg.InvalidPasswordError as exc:
            detail = f"{target.name} refused the login for {username}"
            raise DriverError(self.result(ctx, Outcome.AUTH_FAILED, detail)) from exc
        except (asyncpg.CannotConnectNowError, asyncpg.TooManyConnectionsError) as exc:
            raise DriverError(self.result(ctx, Outcome.UNREACHABLE, str(exc))) from exc
        except asyncpg.PostgresError as exc:  # e.g. no pg_hba.conf entry, or no login right
            raise DriverError(self.result(ctx, Outcome.REJECTED_BY_DEVICE, str(exc))) from exc
        except (OSError, TimeoutError, asyncpg.InterfaceError, asyncpg.InternalClientError) as exc:
            if "rejected SSL upgrade" in str(exc):
                raise self.no_tls(target) from exc
            detail = f"{target.name} did not answer: {exc or type(exc).__name__}"
            raise DriverError(self.result(ctx, Outcome.UNREACHABLE, detail)) from exc
        ctx.transcript.write(
            f"[{target.name}:{target.port}, pinned certificate verified, "
            f"logged in as {username} to {database}]\n"
        )
        return conn

    async def connect(self, target: TargetRef, login: Credential, ctx: DriverContext) -> TlsSession:
        self.require_pin(target)
        ctx.transcript.add_secret(login.secret)
        why: Exception | None = None
        # Roles are the server's, not a database's: any one database will do.
        for database in dict.fromkeys(("postgres", "template1", login.username)):
            try:
                conn = await self._open(target, login.username, login.secret, ctx, database)
            except _AFTER_LOGIN as exc:
                why = exc
            else:
                return TlsSession(login, conn)
        detail = f"{login.username} may not open the postgres database: {why}"
        raise DriverError(self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)) from why

    async def verify(
        self, target: TargetRef, account: AccountRef, secret: str, ctx: DriverContext
    ) -> StepResult:
        ctx.transcript.add_secret(secret)
        try:
            self.require_pin(target)
            conn = await self._open(target, account.username, secret, ctx, "postgres")
        except DriverError as exc:
            return exc.result
        except _AFTER_LOGIN as exc:
            # PostgreSQL checks the password first: getting this far proves it.
            detail = f"{target.name} accepted the password of {account.username} ({exc})"
            return self.result(ctx, Outcome.OK, detail)
        await conn.close(timeout=ctx.connect_timeout)
        return self.result(ctx, Outcome.OK, f"logged in as {account.username} over TLS")

    async def change(
        self,
        session: TlsSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        return await self._set(session, account, new, ctx)

    async def reconcile(
        self, session: TlsSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        return await self._set(session, account, new, ctx)

    async def _set(
        self, session: TlsSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        ctx.transcript.add_secret(new)
        conn: asyncpg.Connection = session.conn
        try:
            row = await conn.fetchrow(
                "SELECT pg_is_in_recovery() AS replica, "
                "current_setting('password_encryption') AS hashing, "
                "(SELECT rolcanlogin FROM pg_roles WHERE rolname = $1) AS can_login, "
                "(SELECT rolvaliduntil < now() FROM pg_roles WHERE rolname = $1) AS expired",
                account.username,
            )
        except asyncpg.PostgresError as exc:
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, str(exc))
        except (OSError, TimeoutError, asyncpg.InterfaceError) as exc:
            return self.result(ctx, Outcome.UNREACHABLE, f"the connection was lost: {exc}")
        why = None
        if row["replica"]:
            why = "this server is a read-only standby; point the target at the primary"
        elif row["can_login"] is None:
            why = f"there is no role {account.username}"
        elif not row["can_login"]:
            why = f"the role {account.username} may not log in (NOLOGIN)"
        elif row["expired"]:
            why = f"the role {account.username} is past its VALID UNTIL date; extend it first"
        if fips.enabled() and row["hashing"] != "scram-sha-256":
            why = "it keeps passwords as MD5, not allowed in FIPS mode; set password_encryption"
        if why:
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, f"{why}. Nothing was changed.")

        scram = row["hashing"] == "scram-sha-256"
        stored = scram_verifier(new) if scram else _md5(new, account.username)
        ctx.transcript.add_secret(stored)
        statement = f"ALTER ROLE {_identifier(account.username)} PASSWORD '{stored}'"
        ctx.transcript.write(statement + "\n")
        try:
            await conn.execute(statement)
        except asyncpg.InsufficientPrivilegeError as exc:
            detail = f"{session.login.username} may not change {account.username}: {exc}"
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)
        except (asyncpg.PostgresConnectionError, asyncpg.AdminShutdownError) as exc:
            return self.result(ctx, Outcome.AMBIGUOUS, f"the connection was lost: {exc}")
        except asyncpg.PostgresError as exc:
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, f"the server refused: {exc}")
        except (OSError, TimeoutError, asyncpg.InterfaceError) as exc:
            return self.result(ctx, Outcome.AMBIGUOUS, f"no answer to the change: {exc}")
        return self.result(ctx, Outcome.OK, "password changed (ALTER ROLE over TLS)")

    async def list_accounts(self, session: TlsSession, ctx: DriverContext) -> list[FoundAccount]:
        try:
            rows = await session.conn.fetch(
                "SELECT rolname, rolsuper, rolcreaterole FROM pg_roles "
                "WHERE rolcanlogin ORDER BY rolname"
            )
        except (OSError, TimeoutError, asyncpg.PostgresError, asyncpg.InterfaceError) as exc:
            detail = f"could not list the roles: {exc}"
            raise DriverError(self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)) from exc
        return [
            FoundAccount(
                r["rolname"],
                privileged=r["rolsuper"] or r["rolcreaterole"],
                detail="superuser" if r["rolsuper"] else None,
            )
            for r in rows
        ]
