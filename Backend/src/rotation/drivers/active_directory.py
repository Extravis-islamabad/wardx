"""Active Directory domain accounts over LDAPS, the controller's certificate pinned.

The target is a writable domain controller. An account changes its own password with the old
and the new one (the "Change Password" right, held by default); a reconcile account needs
"Reset Password" on it. Active Directory takes passwords only over an encrypted connection,
so there is no command line, script or log they could appear in.

An account's name may be ``name``, ``DOMAIN\\name`` or ``name@domain``; a bare name is looked
up in the controller's own domain.
"""

from __future__ import annotations

import asyncio
import re
import ssl
from dataclasses import dataclass

import ldap3
from ldap3.core.exceptions import LDAPException
from ldap3.utils.conv import escape_filter_chars

from src.core.enums import Platform, Protocol
from src.rotation.drivers.base import (
    AccountRef,
    Credential,
    DriverContext,
    DriverError,
    FoundAccount,
    FoundSystem,
    Outcome,
    StepResult,
    TargetRef,
)
from src.rotation.drivers.pinned_tls import PinnedTlsDriver, TlsSession
from src.transport.routeros_api import pinned_context

_READ_ONLY_DC = "1.2.840.113556.1.4.1920"
_DISABLED = 0x2
_BAD_LOGIN = 49
# Windows error codes in a refused bind ("... data 52e ..."). Except for a lockout, the
# controller gives them only when the password itself was right.
_WHY_NOT = {
    "530": "may not sign in at this time",
    "531": "may not sign in from here",
    "532": "has an expired password; reset it through a reconcile account",
    "533": "is disabled",
    "701": "has expired",
    "773": "must change its password first; reset it through a reconcile account",
    "775": "is locked out",
}
# "userAccountControl has the disabled bit" as an LDAP filter.
_IS_DISABLED = "(userAccountControl:1.2.840.113556.1.4.803:=2)"
_PAGE = 500
_POLICY = "0000052D"
_WRONG_OLD = "00000056"


class _PinnedTls(ldap3.Tls):
    """ldap3 builds its own TLS context; this one trusts exactly the pinned certificate."""

    def __init__(self, pem: str) -> None:
        super().__init__(validate=ssl.CERT_REQUIRED)
        self._pem = pem
        self.refused: str | None = None

    def wrap_socket(self, connection, do_handshake=False) -> None:
        try:
            connection.socket = pinned_context(self._pem).wrap_socket(connection.socket)
        except ssl.SSLCertVerificationError as exc:
            self.refused = exc.verify_message
            raise


@dataclass
class _Domain:
    conn: ldap3.Connection
    base: str  # DC=corp,DC=example

    async def close(self) -> None:
        await asyncio.to_thread(self.conn.unbind)

    @property
    def name(self) -> str:
        return ".".join(p.split("=", 1)[1] for p in self.base.split(","))


def _bare(username: str) -> str:
    return username.rsplit("\\", 1)[-1]


class ActiveDirectoryDriver(PinnedTlsDriver):
    platform = Platform.ACTIVE_DIRECTORY
    protocols = frozenset({Protocol.LDAPS})
    kept = "not needed: Active Directory stores the change at once"

    async def domain_of(self, target: TargetRef, ctx: DriverContext) -> str:
        """The DNS name of the domain the controller serves (no login)."""
        self.require_pin(target)
        tls = _PinnedTls(target.pinned_tls_pem)
        try:
            domain = await asyncio.to_thread(self._open, target, ctx, tls)
        except LDAPException as exc:
            if tls.refused:
                raise await self.certificate_refused(target, ctx, tls.refused) from exc
            detail = f"{target.name} did not answer: {exc}"
            raise DriverError(self.result(ctx, Outcome.UNREACHABLE, detail)) from exc
        await domain.close()
        return domain.name

    def _open(self, target: TargetRef, ctx: DriverContext, tls: _PinnedTls) -> _Domain:
        """Connect, and ask the controller which domain it serves (no login needed)."""
        server = ldap3.Server(
            target.address,
            port=target.port,
            use_ssl=True,
            tls=tls,
            get_info=ldap3.NONE,
            connect_timeout=ctx.connect_timeout,
        )
        conn = ldap3.Connection(
            server,
            receive_timeout=max(1, int(ctx.command_timeout)),  # whole seconds on Linux
            auto_referrals=False,
            check_names=False,
        )
        conn.open()
        conn.search(
            "",
            "(objectClass=*)",
            ldap3.BASE,
            attributes=["defaultNamingContext", "supportedCapabilities"],
        )
        found = conn.response[0]["raw_attributes"] if conn.response else {}
        base = b"".join(found.get("defaultNamingContext", [])).decode()
        if not base:
            conn.unbind()
            raise DriverError(
                self.result(
                    ctx,
                    Outcome.REJECTED_BY_DEVICE,
                    f"{target.name} does not answer as an Active Directory domain controller",
                )
            )
        if _READ_ONLY_DC.encode() in found.get("supportedCapabilities", []):
            conn.unbind()
            raise DriverError(
                self.result(
                    ctx,
                    Outcome.REJECTED_BY_DEVICE,
                    f"{target.name} is a read-only domain controller; use a writable one",
                )
            )
        return _Domain(conn, base)

    def _login(self, target: TargetRef, login: Credential, ctx: DriverContext) -> _Domain:
        tls = _PinnedTls(target.pinned_tls_pem)
        try:
            domain = self._open(target, ctx, tls)
        except LDAPException as exc:
            if tls.refused:
                raise _CertificateRefused(tls.refused) from exc
            detail = f"{target.name} did not answer: {exc}"
            raise DriverError(self.result(ctx, Outcome.UNREACHABLE, detail)) from exc
        user, conn = login.username, domain.conn
        full = user if "@" in user or "\\" in user else f"{user}@{domain.name}"
        try:
            # An empty password would be an anonymous bind, which "succeeds".
            accepted = bool(login.secret) and conn.rebind(
                full, login.secret, authentication=ldap3.SIMPLE
            )
        except LDAPException as exc:
            detail = f"{target.name} did not answer the login: {exc}"
            raise DriverError(self.result(ctx, Outcome.UNREACHABLE, detail)) from exc
        if accepted:
            ctx.transcript.write(
                f"[{target.name}:{target.port}, pinned certificate verified, "
                f"logged in to {domain.name} as {full}]\n"
            )
            return domain
        code, message = conn.result.get("result"), str(conn.result.get("message", ""))
        conn.unbind()
        found = re.search(r"data ([0-9a-f]+)", message)
        why = _WHY_NOT.get(found.group(1)) if found else None
        if why:
            raise DriverError(self.result(ctx, Outcome.REJECTED_BY_DEVICE, f"{full} {why}"))
        if code == _BAD_LOGIN or not login.secret:
            detail = f"{target.name} refused the login for {full}"
            raise DriverError(self.result(ctx, Outcome.AUTH_FAILED, detail))
        detail = f"{target.name} refused the login: {conn.result.get('description')} {message}"
        raise DriverError(self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail))

    async def connect(self, target: TargetRef, login: Credential, ctx: DriverContext) -> TlsSession:
        self.require_pin(target)
        ctx.transcript.add_secret(login.secret)
        try:
            domain = await asyncio.to_thread(self._login, target, login, ctx)
        except _CertificateRefused as exc:
            raise await self.certificate_refused(target, ctx, str(exc)) from exc
        return TlsSession(login, domain)

    async def verify(
        self, target: TargetRef, account: AccountRef, secret: str, ctx: DriverContext
    ) -> StepResult:
        try:
            session = await self.connect(target, Credential(account.username, secret), ctx)
        except DriverError as exc:
            return exc.result
        await session.close()
        return self.result(ctx, Outcome.OK, f"logged in as {account.username} over LDAPS")

    async def change(
        self,
        session: TlsSession,
        account: AccountRef,
        current: str | None,
        new: str,
        ctx: DriverContext,
    ) -> StepResult:
        if current is not None:
            ctx.transcript.add_secret(current)
        ctx.transcript.add_secret(new)
        return await asyncio.to_thread(self._set, session, account.username, current, new, ctx)

    async def reconcile(
        self, session: TlsSession, account: AccountRef, new: str, ctx: DriverContext
    ) -> StepResult:
        return await self.change(session, account, None, new, ctx)

    def _find(self, domain: _Domain, username: str) -> list[dict]:
        name = escape_filter_chars(_bare(username))
        by = "userPrincipalName" if "@" in name else "sAMAccountName"
        domain.conn.search(
            domain.base,
            f"(&(objectCategory=person)(objectClass=user)({by}={name}))",
            ldap3.SUBTREE,
            attributes=["userAccountControl"],
            size_limit=2,
        )
        found = [e for e in domain.conn.response or [] if e["type"] == "searchResEntry"]
        if not found and "@" in username:
            # name@domain also works for an account without that explicit logon name.
            local, _, suffix = username.partition("@")
            if suffix.lower() == domain.name.lower():
                return self._find(domain, local)
        return found

    def _set(
        self, session: TlsSession, username: str, current: str | None, new: str, ctx: DriverContext
    ) -> StepResult:
        """``current``: the account changes its own password; without it, it is a reset."""
        domain: _Domain = session.conn
        try:
            found = self._find(domain, username)
        except LDAPException as exc:
            return self.result(ctx, Outcome.UNREACHABLE, f"the connection was lost: {exc}")
        why = None
        if len(found) != 1:
            why = f"there is no single account {username} in {domain.name}"
        elif int(found[0]["raw_attributes"]["userAccountControl"][0]) & _DISABLED:
            why = f"{username} is disabled"
        if why:
            detail = f"{why}. Nothing was changed."
            return self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)

        dn, conn = found[0]["dn"], domain.conn
        ctx.transcript.write(f"[{'change' if current else 'reset'} unicodePwd of {dn}]\n")
        try:
            done = conn.extend.microsoft.modify_password(dn, new, current)
        except LDAPException as exc:
            return self.result(ctx, Outcome.AMBIGUOUS, f"no answer to the change: {exc}")
        if done:
            return self.result(ctx, Outcome.OK, "password changed over LDAPS")
        answer, message = conn.result["description"], str(conn.result.get("message", ""))
        if current and _WRONG_OLD in message:
            return self.result(ctx, Outcome.AUTH_FAILED, "the current password was not accepted")
        if _POLICY in message.upper():
            detail = "the domain's password policy refused it (length, history, or minimum age)"
        elif answer == "insufficientAccessRights":
            detail = f"{session.login.username} may not set the password of {username}"
        else:
            detail = f"the controller refused: {answer} {message[:200]}"
        return self.result(ctx, Outcome.REJECTED_BY_DEVICE, detail)

    def _entries(
        self, session: TlsSession, ctx: DriverContext, what: str, attributes: list[str]
    ) -> list[dict[str, str]]:
        domain: _Domain = session.conn
        try:
            rows = domain.conn.extend.standard.paged_search(
                domain.base,
                f"(&{what}(!{_IS_DISABLED}))",
                attributes=attributes,
                paged_size=_PAGE,
                generator=True,
            )
            return [
                {
                    name: values[0].decode("utf-8", "replace")
                    for name, values in row["raw_attributes"].items()
                    if values
                }
                for row in rows
                if row["type"] == "searchResEntry"
            ]
        except LDAPException as exc:
            detail = f"could not read the directory: {exc}"
            raise DriverError(self.result(ctx, Outcome.UNREACHABLE, detail)) from exc

    async def list_accounts(self, session: TlsSession, ctx: DriverContext) -> list[FoundAccount]:
        """Enabled people and service accounts; privileged: whoever Active Directory itself
        protects as a member of an administrative group (adminCount)."""
        found = await asyncio.to_thread(
            self._entries,
            session,
            ctx,
            "(objectCategory=person)(objectClass=user)",
            ["sAMAccountName", "adminCount", "displayName"],
        )
        return [
            FoundAccount(
                row["sAMAccountName"],
                privileged=row.get("adminCount") == "1",
                detail=row.get("displayName"),
            )
            for row in found
            if "sAMAccountName" in row
        ]

    async def list_systems(self, session: TlsSession, ctx: DriverContext) -> list[FoundSystem]:
        """The computers joined to the domain."""
        found = await asyncio.to_thread(
            self._entries,
            session,
            ctx,
            "(objectCategory=computer)",
            ["dNSHostName", "operatingSystem"],
        )
        return [
            FoundSystem(row["dNSHostName"].lower(), row.get("operatingSystem"))
            for row in found
            if "dNSHostName" in row
        ]


class _CertificateRefused(Exception):
    pass
