"""Applications of a Microsoft Entra ID tenant (Azure): new client secrets (CLOUD_KEYS.md), and
who is in the tenant (DISCOVERY.md).

The user name is the application's id (client id), the password its client secret. An application
changes its own secret with the Graph permission Application.ReadWrite.OwnedBy when it owns itself.
"""

from __future__ import annotations

import secrets

from src.core.enums import Platform, Protocol
from src.rotation.drivers import entra
from src.rotation.drivers.base import (
    AccountRef,
    Capability,
    Credential,
    DriverContext,
    DriverError,
    FoundAccount,
    Identity,
    Issued,
    Outcome,
    StepResult,
    TargetRef,
)
from src.rotation.drivers.entra import GraphSession
from src.rotation.policy import PasswordPolicy, platform_default

_HINT = 3  # how many first characters of a secret Microsoft shows


def _path(account: AccountRef) -> str:
    if not entra.GUID.fullmatch(account.username):
        raise entra.refused(f"{account.username[:60]} is not the id of an application (client id)")
    return f"/applications(appId='{account.username}')"


class AzureAppDriver:
    platform = Platform.AZURE
    protocols = frozenset({Protocol.API})
    identities: frozenset[Identity] = frozenset()
    capabilities = frozenset(
        {
            Capability.VERIFY,
            Capability.CHANGE_SELF,
            Capability.CHANGE_VIA_RECONCILE,
            Capability.ISSUED,
        }
    )
    default_policy: PasswordPolicy = platform_default(Platform.AZURE)
    # What an attempt of this job made and could not keep is found by its name and removed.
    asks_again = True

    async def connect(
        self, target: TargetRef, login: Credential, ctx: DriverContext
    ) -> GraphSession:
        return await entra.sign_in(target, login, ctx)

    async def verify(
        self, target: TargetRef, account: AccountRef, secret: str, ctx: DriverContext
    ) -> StepResult:
        try:
            await self.connect(target, Credential(account.username, secret), ctx)
        except DriverError as exc:
            return exc.result
        return StepResult(Outcome.OK, f"Entra ID accepts the secret of {account.username}")

    @staticmethod
    def wrong_secret(current: str) -> str:
        return secrets.token_urlsafe(30)

    @staticmethod
    async def _secrets(session: GraphSession, account: AccountRef) -> list[dict]:
        status, data, says = await session.ask(
            "GET", f"{_path(account)}?$select=appId,passwordCredentials"
        )
        if status != 200:
            raise entra.refused(
                f"Microsoft Graph does not show application {account.username} ({status}). {says}",
                Outcome.REJECTED_BY_DEVICE,
            )
        return data.get("passwordCredentials") or []

    @staticmethod
    async def _remove(session: GraphSession, account: AccountRef, one: dict) -> None:
        path, body = f"{_path(account)}/removePassword", {"keyId": one.get("keyId")}
        status, _, says = await session.ask("POST", path, body)
        if status not in (200, 204, 404):
            raise entra.refused(
                f"Microsoft Graph did not remove the secret {one.get('hint')}... of application "
                f"{account.username} ({status}). {says}",
                Outcome.REJECTED_BY_DEVICE,
            )

    async def issue(
        self, session: GraphSession, account: AccountRef, ctx: DriverContext
    ) -> tuple[StepResult, Issued | None]:
        try:
            for one in await self._secrets(session, account):
                if one.get("displayName") == ctx.mark:
                    await self._remove(session, account, one)
            status, data, says = await session.ask(
                "POST",
                f"{_path(account)}/addPassword",
                {"passwordCredential": {"displayName": ctx.mark}},
            )
        except DriverError as exc:
            return exc.result, None
        if status != 200:
            detail = f"Microsoft Graph made no new secret for {account.username} ({status}). {says}"
            return StepResult(Outcome.REJECTED_BY_DEVICE, detail[:400]), None
        if not (secret := data.get("secretText")):
            return StepResult(Outcome.AMBIGUOUS, "Microsoft Graph answered without a secret"), None
        ctx.transcript.add_secret(secret)
        until = str(data.get("endDateTime") or "")[:10]
        return StepResult(Outcome.OK, f"Entra ID made a new secret, valid until {until}"), Issued(
            secret
        )

    async def take_off(
        self,
        session: GraphSession,
        account: AccountRef,
        value: str,
        kept: str | None,
        ctx: DriverContext,
    ) -> StepResult:
        """Microsoft shows only how a secret begins; the new one also has this job's name."""
        if not value:
            return StepResult(Outcome.OK, "PAMX had no secret before, so it removed none")
        try:
            alike = [
                one
                for one in await self._secrets(session, account)
                if one.get("hint") == value[:_HINT]
                and (one.get("displayName") == ctx.mark) == (kept is None)
            ]
            if len(alike) > 1:
                detail = (
                    f"{len(alike)} secrets of application {account.username} begin with "
                    f"{value[:_HINT]}; remove the old one in the Entra admin center"
                )
                return StepResult(Outcome.REJECTED_BY_DEVICE, detail)
            for one in alike:
                await self._remove(session, account, one)
        except DriverError as exc:
            return exc.result
        done = "secret removed" if alike else "Entra ID does not have that secret any more"
        return StepResult(Outcome.OK, done)

    async def list_accounts(self, session: GraphSession, ctx: DriverContext) -> list[FoundAccount]:
        """People that may sign in and applications; privileged: whoever holds an admin role."""
        admins: dict[str, str] = {}
        async for role in session.pages("/directoryRoles?$select=id,displayName", "the roles"):
            name = str(role.get("displayName") or "")
            if "Administrator" not in name:
                continue
            path = f"/directoryRoles/{role['id']}/members?$select=id,appId"
            async for one in session.pages(path, f"who is {name}"):
                admins[one.get("id") or ""] = admins[one.get("appId") or ""] = name
        found = []
        fields = "id,userPrincipalName,displayName,accountEnabled"
        async for one in session.pages(f"/users?$select={fields}&$top=999", "the users"):
            if one.get("accountEnabled") and one.get("userPrincipalName"):
                named = [one.get("displayName"), admins.get(one["id"])]
                found.append(
                    FoundAccount(
                        one["userPrincipalName"],
                        one["id"] in admins,
                        ", ".join(x for x in named if x)[:300] or None,
                    )
                )
        path = "/applications?$select=appId,displayName&$top=999"
        async for one in session.pages(path, "the applications"):
            named = ["application", one.get("displayName"), admins.get(one["appId"])]
            detail = ", ".join(x for x in named if x)[:300]
            found.append(FoundAccount(one["appId"], one["appId"] in admins, detail))
        return found
