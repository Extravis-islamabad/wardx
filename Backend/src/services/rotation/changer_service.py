"""Password changers administrators write (ROTATION.md §19).

A script is typed on devices as a privileged login, so writing one is for administrators only,
and every change is audited with the script before and after.
"""

from __future__ import annotations

import uuid
from typing import Any

from src.contracts.dto.rotation.changer_dto import ChangerScript, PasswordChangerDTO, ScriptLine
from src.core.context import Actor
from src.errors.exceptions import AppError, ConflictError, NotFoundError
from src.repositories.inventory.changer_repository import ChangerRepository
from src.rotation.drivers.scripted import PLACEHOLDER
from src.services.audit.audit_service import AuditService

# What may be filled in, by part of the script.
_ALLOWED = {
    "setup": frozenset(),
    "change": frozenset({"username", "current", "new"}),
    "reset": frozenset({"username", "new"}),
    "save": frozenset(),
}


class InvalidChanger(AppError):
    status_code = 422
    code = "invalid_changer"


def _names(text: str | None) -> set[str]:
    return set(PLACEHOLDER.findall(text or ""))


def check_script(script: ChangerScript) -> None:
    """Refuse a script that could not work, or would set a password it never asked for."""
    listing = script.accounts
    if not (script.change or script.reset or listing):
        raise InvalidChanger("Write the steps for a change, a reset, or a list of accounts")
    if listing:
        if _names(listing.send):
            raise InvalidChanger("The command that lists the accounts is typed as it is")
        if listing.line.count("{username}") != 1 or _names(listing.line) - {"username", "any"}:
            raise InvalidChanger(
                "The line of an account has {username} once, and {any} for other words"
            )
    parts = {
        "setup": tuple(ScriptLine(s) for s in script.setup),
        "change": script.change,
        "reset": script.reset,
        "save": script.save,
    }
    for part, lines in parts.items():
        for line in lines:
            if odd := _names(line.send) - _ALLOWED[part]:
                raise InvalidChanger(f"{{{sorted(odd)[0]}}} cannot be used in the {part} steps")
            if _names(line.wait) or _names(line.must_show) - {"username"}:
                raise InvalidChanger("Only {username} can be part of a text to look for")
        if lines and lines[0].wait:
            raise InvalidChanger(f"The first line of the {part} steps is typed at the prompt")
        if part in ("change", "reset") and lines:
            used = set().union(*(_names(line.send) for line in lines))
            if "new" not in used:
                raise InvalidChanger(f"The {part} steps never type {{new}}")
            if part == "reset" and "username" not in used:
                raise InvalidChanger("The reset steps never say {username}")


class ChangerService:
    def __init__(self, changers: ChangerRepository, audit: AuditService) -> None:
        self._changers = changers
        self._audit = audit

    async def list(self) -> list[PasswordChangerDTO]:
        return await self._changers.list()

    async def _get(self, changer_id: uuid.UUID, *, lock: bool = False) -> PasswordChangerDTO:
        changer = await self._changers.get(changer_id, lock=lock)
        if changer is None:
            raise NotFoundError("Password changer not found")
        return changer

    async def create(self, actor: Actor, values: dict[str, Any]) -> PasswordChangerDTO:
        script = ChangerScript.load(values["script"])
        check_script(script)
        changer = await self._changers.create(
            {**values, "script": script.dump(), "created_by": actor.id}
        )
        await self._record(actor, "changer.create", changer, after=script.dump())
        return changer

    async def update(
        self, actor: Actor, changer_id: uuid.UUID, changes: dict[str, Any]
    ) -> PasswordChangerDTO:
        before = await self._get(changer_id, lock=True)
        details: dict[str, Any] = {"targets": before.target_count}
        if "script" in changes:
            script = ChangerScript.load(changes["script"])
            check_script(script)
            changes = {**changes, "script": script.dump()}
            if script != before.script:
                details |= {"before": before.script.dump(), "after": script.dump()}
        await self._changers.update(changer_id, changes)
        after = await self._get(changer_id)
        await self._record(actor, "changer.update", after, **details)
        return after

    async def delete(self, actor: Actor, changer_id: uuid.UUID) -> None:
        changer = await self._get(changer_id, lock=True)
        if changer.target_count:
            raise ConflictError(f"{changer.target_count} targets use this password changer")
        await self._changers.delete(changer_id)
        await self._record(actor, "changer.delete", changer, before=changer.script.dump())

    async def _record(
        self, actor: Actor, action: str, changer: PasswordChangerDTO, **details: Any
    ) -> None:
        await self._audit.record(
            actor,
            action,
            object_type="changer",
            object_id=changer.id,
            details={"name": changer.name, **details},
        )
        await self._changers.commit()
