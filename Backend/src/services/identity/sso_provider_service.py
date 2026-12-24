"""Keeping the identity providers people may sign in through."""

from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import urlsplit

from src.contracts.dto.identity.sso_dto import SsoProviderDTO
from src.core.context import Actor
from src.core.enums import SsoKind
from src.errors.exceptions import AppError, NotFoundError
from src.repositories.identity.role_repository import RoleRepository
from src.repositories.identity.sso_repository import SsoRepository
from src.services.audit.audit_service import AuditService
from src.services.vault.vault_service import VaultService
from src.transport import webhook
from src.transport.sso import oidc, saml
from src.transport.sso.claims import SsoError
from src.transport.tickets.https_client import HttpsClient, TicketSystemError

SSO_SECRET = "sso_client"


class InvalidProvider(AppError):
    status_code = 422
    code = "invalid_sso_provider"


def _address(value: str, what: str) -> None:
    try:
        webhook.parse(value)
    except webhook.WebhookError as exc:
        raise InvalidProvider(f"{what}: {exc}") from exc


def checked(values: dict[str, Any]) -> dict[str, Any]:
    """The values with what the kind does not use emptied, or InvalidProvider."""
    values["console_url"] = values["console_url"].rstrip("/")
    console = urlsplit(values["console_url"])
    # Browsers only: a console tried out on this machine may be without TLS.
    if not (console.scheme == "http" and console.hostname in ("localhost", "127.0.0.1")):
        _address(values["console_url"], "The console's address")
    if console.path or console.query or console.fragment:
        raise InvalidProvider("The console's address ends after the host and port")
    if values["kind"] == SsoKind.OIDC:
        _address(values["issuer"], "The issuer")
        if not values.get("client_id"):
            raise InvalidProvider("Give the client ID the provider made for PAMX")
        if not values["claim_username"]:
            raise InvalidProvider("Say which claim holds the user name")
        if "openid" not in values["scopes"].split():
            values["scopes"] = f"openid {values['scopes']}"
        try:
            HttpsClient(values["issuer"], values.get("ca_pem")).context()
        except TicketSystemError as exc:
            raise InvalidProvider(str(exc)) from exc
        return {**values, "sign_in_url": None, "certificates": None}
    _address(values.get("sign_in_url") or "", "The sign-in address")
    try:
        saml.certificates(values.get("certificates") or "")
    except SsoError as exc:
        raise InvalidProvider(str(exc)) from exc
    return {**values, "client_id": None, "ca_pem": None}


class SsoProviderService:
    def __init__(
        self,
        repo: SsoRepository,
        roles: RoleRepository,
        vault: VaultService,
        audit: AuditService,
    ) -> None:
        self._repo = repo
        self._roles = roles
        self._vault = vault
        self._audit = audit

    async def providers(self) -> list[SsoProviderDTO]:
        return await self._repo.providers()

    async def enabled(self) -> list[SsoProviderDTO]:
        return await self._repo.enabled()

    async def get(self, provider_id: uuid.UUID) -> SsoProviderDTO:
        provider = await self._repo.provider(provider_id)
        if provider is None:
            raise NotFoundError("Provider not found")
        return provider

    async def secret(self, provider: SsoProviderDTO) -> str:
        return await self._vault.read(
            owner_type=SSO_SECRET, owner_id=provider.id, version=provider.secret_version
        )

    async def save(
        self, actor: Actor, provider_id: uuid.UUID | None, values: dict[str, Any]
    ) -> SsoProviderDTO:
        """``client_secret``: a new one, or None to keep the one there is."""
        current = await self.get(provider_id) if provider_id else None
        secret = values.pop("client_secret", None)
        values = checked(values)
        if current and values["kind"] != current.kind:
            raise InvalidProvider("Add a new provider for another kind")
        oidc_kind = values["kind"] == SsoKind.OIDC
        if oidc_kind and not secret:
            if current is None:
                raise InvalidProvider("Give the client secret")
            if any(values[f] != getattr(current, f) for f in ("issuer", "client_id", "ca_pem")):
                # Or whoever may edit this could have the stored secret sent to them.
                raise InvalidProvider("Give the client secret again when the issuer changes")
        for role_id in sorted(
            {m["custom_role_id"] for m in values["role_mappings"] if m.get("custom_role_id")}
        ):
            if await self._roles.get(uuid.UUID(role_id), lock=True) is None:
                raise NotFoundError("Role not found")
        saved = await self._repo.save(provider_id, {**values, "last_problem": None})
        if oidc_kind and secret:
            await self._vault.shred(SSO_SECRET, [saved])
            version = (current.secret_version if current else 0) + 1
            await self._vault.store(
                owner_type=SSO_SECRET,
                owner_id=saved,
                version=version,
                plaintext=secret,
                created_by=actor.id,
            )
            await self._repo.save(saved, {"secret_version": version})
        provider = await self.get(saved)
        await self._record(
            actor,
            "sso_provider.update" if provider_id else "sso_provider.create",
            provider,
            kind=provider.kind,
            enabled=provider.enabled,
            issuer=provider.issuer,
            certificates_changed=bool(current and current.certificates != provider.certificates),
            secret_changed=bool(oidc_kind and secret),
            role_mappings=provider.role_mappings,
            default_role=provider.default_role,
            link_existing=provider.link_existing,
            mfa_done=provider.mfa_done,
        )
        oidc.forget()
        return provider

    async def delete(self, actor: Actor, provider_id: uuid.UUID) -> None:
        provider = await self.get(provider_id)
        await self._vault.shred(SSO_SECRET, [provider_id])
        await self._repo.delete(provider_id)
        await self._record(actor, "sso_provider.delete", provider, people=provider.people)

    async def test(self, provider_id: uuid.UUID) -> str:
        """Whether an OIDC issuer answers. For SAML only a sign-in shows it."""
        provider = await self.get(provider_id)
        await self._repo.rollback()  # no transaction stays open while the other side answers
        if provider.kind != SsoKind.OIDC:
            ends = min(
                c.not_valid_after_utc for c in saml.certificates(provider.certificates or "")
            )
            return f"The provider's certificate is valid until {ends:%Y-%m-%d}. Try a sign-in"
        try:
            return await oidc.reachable(provider)
        except SsoError as exc:
            raise InvalidProvider(str(exc)) from exc

    async def _record(
        self, actor: Actor, action: str, provider: SsoProviderDTO, /, **details
    ) -> None:
        await self._audit.record(
            actor,
            action,
            object_type="sso_provider",
            object_id=provider.id,
            details={"name": provider.name, **details},
        )
        await self._repo.commit()


def read_metadata(xml: str) -> dict[str, str]:
    try:
        return saml.read_metadata(xml)
    except SsoError as exc:
        raise InvalidProvider(str(exc)) from exc
