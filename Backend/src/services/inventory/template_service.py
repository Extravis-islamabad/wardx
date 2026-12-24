"""Secret templates: what fields an account of a kind has.

A field that accounts already filled in cannot be removed, turned secret (or back) or change
its kind: that would strand or expose the values. Its label, help and whether it is required
can change at any time.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from src.contracts.dto.inventory.template_dto import SecretTemplateDTO, TemplateFieldDTO
from src.core.context import Actor
from src.core.enums import FieldKind
from src.errors.exceptions import AppError, ConflictError, NotFoundError
from src.repositories.inventory.template_repository import TemplateRepository
from src.services.audit.audit_service import AuditService

_KEY_LENGTH = 40


class InvalidTemplate(AppError):
    status_code = 422
    code = "invalid_template"


def _new_key(label: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:_KEY_LENGTH] or "field"
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    return key


def _build_fields(
    asked: list[dict[str, Any]], current: tuple[TemplateFieldDTO, ...] = ()
) -> list[TemplateFieldDTO]:
    """The fields as stored. One without a key is new; a key must be the template's own."""
    known = {f.key for f in current}
    taken = set(known)
    seen: set[str] = set()
    out: list[TemplateFieldDTO] = []
    for raw in asked:
        key = raw.get("key") or _new_key(raw["label"], taken)
        if raw.get("key") and key not in known:
            raise InvalidTemplate(f"This template has no field '{key}'")
        if key in seen:
            raise InvalidTemplate(f"The field '{key}' is there twice")
        taken.add(key)
        seen.add(key)
        field = TemplateFieldDTO.load({**raw, "key": key})
        if field.secret and field.kind not in (FieldKind.TEXT, FieldKind.NOTES):
            raise InvalidTemplate(f"'{field.label}': only text and notes can be secret")
        if (field.kind == FieldKind.CHOICE) != bool(field.options):
            raise InvalidTemplate(f"'{field.label}': a choice, and only a choice, needs options")
        out.append(field)
    labels = [f.label.lower() for f in out]
    if len(set(labels)) != len(labels):
        raise InvalidTemplate("Two fields have the same label")
    return out


class TemplateService:
    def __init__(self, templates: TemplateRepository, audit: AuditService) -> None:
        self._templates = templates
        self._audit = audit

    async def list(self) -> list[SecretTemplateDTO]:
        return await self._templates.list()

    async def _get(self, template_id: uuid.UUID, *, lock: bool = False) -> SecretTemplateDTO:
        template = await self._templates.get(template_id, lock=lock)
        if template is None:
            raise NotFoundError("Template not found")
        return template

    async def create(self, actor: Actor, values: dict[str, Any]) -> SecretTemplateDTO:
        fields = _build_fields(values["fields"])
        template = await self._templates.create(
            {**values, "fields": [f.dump() for f in fields], "created_by": actor.id}
        )
        await self._audit.record(
            actor,
            "template.create",
            object_type="template",
            object_id=template.id,
            details={"name": template.name, "fields": [f.key for f in fields]},
        )
        await self._templates.commit()
        return template

    async def update(
        self, actor: Actor, template_id: uuid.UUID, changes: dict[str, Any]
    ) -> SecretTemplateDTO:
        before = await self._get(template_id, lock=True)
        details: dict[str, Any] = {"name": changes.get("name", before.name)}
        if changes.get("secret_type", before.secret_type) != before.secret_type:
            if before.account_count:
                raise ConflictError("Credentials use this type; its secret type cannot change")
            details["secret_type"] = changes["secret_type"]
        if "fields" in changes:
            after = _build_fields(changes["fields"], before.fields)
            await self._check_in_use(before, after)
            details["added_or_changed"] = [f.key for f in after if f not in before.fields]
            details["removed"] = [
                f.key for f in before.fields if f.key not in {a.key for a in after}
            ]
            changes = {**changes, "fields": [f.dump() for f in after]}
        await self._templates.update(template_id, changes)
        await self._audit.record(
            actor,
            "template.update",
            object_type="template",
            object_id=template_id,
            details={**details, "accounts": before.account_count},
        )
        await self._templates.commit()
        return await self._get(template_id)

    async def _check_in_use(self, before: SecretTemplateDTO, after: list[TemplateFieldDTO]) -> None:
        if not before.account_count:
            return
        now = {f.key: f for f in after}
        for old in before.fields:
            new = now.get(old.key)
            if new and (new.secret, new.kind) == (old.secret, old.kind):
                continue
            if count := await self._templates.accounts_with_field(before.id, old.key):
                what = "change its kind or secrecy" if new else "remove it"
                raise ConflictError(
                    f"{count} credentials have a value in '{old.label}'; "
                    f"clear those before you {what}"
                )

    async def delete(self, actor: Actor, template_id: uuid.UUID) -> None:
        template = await self._get(template_id, lock=True)
        if template.account_count:
            raise ConflictError(f"{template.account_count} credentials use this type")
        await self._templates.delete(template_id)
        await self._audit.record(
            actor,
            "template.delete",
            object_type="template",
            object_id=template_id,
            details={"name": template.name},
        )
        await self._templates.commit()
