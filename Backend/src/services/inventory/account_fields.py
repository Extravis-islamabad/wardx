"""The template fields of an account.

Plain values sit on the account row, readable by whoever can list it. Secret ones are sealed
together as one vault document and leave it only with the account's secret: on a check-out
reveal or break-glass. Audit events name the fields, never the values.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Mapping, Sequence

from src.contracts.dto.inventory.account_dto import AccountDTO
from src.contracts.dto.inventory.template_dto import (
    RevealedFieldDTO,
    SecretTemplateDTO,
    TemplateFieldDTO,
)
from src.core.context import Actor
from src.core.enums import FieldKind
from src.errors.exceptions import AppError, ConflictError, NotFoundError
from src.repositories.inventory.account_repository import AccountRepository
from src.repositories.inventory.template_repository import TemplateRepository
from src.services.vault.vault_service import VaultService

# vault.secrets owner_type for the sealed fields of an account.
ACCOUNT_FIELDS = "account_fields"
# ... and for the content of a file kept with one (account_file_service.py).
ACCOUNT_FILE = "account_file"


async def shred_extras(
    vault: VaultService, accounts: AccountRepository, account_ids: Sequence[uuid.UUID]
) -> None:
    """Before accounts are deleted: what the vault holds besides their secrets."""
    await vault.shred(ACCOUNT_FIELDS, account_ids)
    if files := await accounts.file_ids(account_ids):
        await vault.shred(ACCOUNT_FILE, files)


class InvalidField(AppError):
    status_code = 422
    code = "invalid_field"


def _check_value(field: TemplateFieldDTO, value: str) -> None:
    if field.kind == FieldKind.URL and not value.lower().startswith(("https://", "http://")):
        raise InvalidField(f"'{field.label}' must start with https:// or http://")
    if field.kind == FieldKind.NUMBER and not re.fullmatch(r"-?\d+(\.\d+)?", value):
        raise InvalidField(f"'{field.label}' must be a number")
    if field.kind == FieldKind.CHOICE and value not in field.options:
        raise InvalidField(f"'{field.label}' must be one of: {', '.join(field.options)}")


class AccountFields:
    def __init__(
        self, templates: TemplateRepository, accounts: AccountRepository, vault: VaultService
    ) -> None:
        self._templates = templates
        self._accounts = accounts
        self._vault = vault

    async def template(self, template_id: uuid.UUID) -> SecretTemplateDTO:
        """The template, held unchanged until the transaction ends."""
        template = await self._templates.get(template_id, share=True)
        if template is None:
            raise NotFoundError("Template not found")
        return template

    async def apply(
        self,
        actor: Actor,
        account: AccountDTO,
        template: SecretTemplateDTO | None,
        values: Mapping[str, str | None],
    ) -> list[str]:
        """Give the account this template and these values; returns the keys that changed.

        A key left out keeps its value and an empty one clears it. Values the template has no
        matching field for are dropped. The caller holds the account row lock.
        """
        if template and template.secret_type != account.secret_type:
            raise ConflictError("This template is for another type of secret")
        fields = {f.key: f for f in template.fields} if template else {}
        if unknown := sorted(set(values) - set(fields)):
            raise InvalidField(f"The template has no field: {', '.join(unknown)}")
        old = {f.key: f for f in account.template.fields} if account.template else {}

        def fits(key: str) -> bool:
            new, was = fields.get(key), old.get(key)
            return bool(new and was and (new.secret, new.kind) == (was.secret, was.kind))

        plain = {k: v for k, v in account.field_values.items() if fits(k)}
        before = await self._sealed(account)
        sealed = {k: v for k, v in before.items() if fits(k)}
        for key, value in values.items():
            store = sealed if fields[key].secret else plain
            text = (value or "").strip("\r\n") if fields[key].secret else (value or "").strip()
            if text.strip():
                _check_value(fields[key], text)
                store[key] = text
            else:
                store.pop(key, None)
        if missing := [
            f.label for f in fields.values() if f.required and f.key not in {**plain, **sealed}
        ]:
            raise InvalidField(f"Fill in: {', '.join(missing)}")

        changes: dict = {"template_id": template.id if template else None, "field_values": plain}
        if sealed != before:
            changes["fields_version"] = await self._store(actor, account, sealed)
            changes["secret_fields"] = sorted(sealed)
        await self._accounts.update(account.id, changes)
        was_all, now_all = {**account.field_values, **before}, {**plain, **sealed}
        return sorted(k for k in {*was_all, *now_all} if was_all.get(k) != now_all.get(k))

    async def reveal(self, account: AccountDTO) -> list[RevealedFieldDTO]:
        sealed = await self._sealed(account)
        fields = account.template.fields if account.template else ()
        return [RevealedFieldDTO(f.key, f.label, sealed[f.key]) for f in fields if f.key in sealed]

    async def shred(self, account_ids: Sequence[uuid.UUID]) -> None:
        await shred_extras(self._vault, self._accounts, account_ids)

    async def _sealed(self, account: AccountDTO) -> dict[str, str]:
        if account.fields_version == 0:
            return {}
        return json.loads(
            await self._vault.read(
                owner_type=ACCOUNT_FIELDS, owner_id=account.id, version=account.fields_version
            )
        )

    async def _store(self, actor: Actor, account: AccountDTO, sealed: dict[str, str]) -> int:
        if not sealed:
            await self._vault.shred(ACCOUNT_FIELDS, [account.id])
            return 0
        if account.extra_lock:
            raise ConflictError("The extra lock covers the password only; leave these empty")
        version = await self._vault.next_version(ACCOUNT_FIELDS, account.id)
        await self._vault.store(
            owner_type=ACCOUNT_FIELDS,
            owner_id=account.id,
            version=version,
            plaintext=json.dumps(sealed),
            created_by=actor.id,
        )
        return version
