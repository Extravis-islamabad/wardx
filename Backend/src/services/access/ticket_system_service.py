"""Ticket systems: keeping them, asking them about tickets, and writing on tickets.

A folder's approval policy may name a system. A request for access then needs a ticket that
exists there, is open and, if the system says so, is assigned to the person asking. When the
system cannot be asked there is no request: an outage never opens a way around it. An
administrator can switch a system off, which leaves only the format check, and is audited.
Notes are written later (the scheduler), so a slow system never holds up a decision.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

import structlog

from src.contracts.dto.access.ticket_system_dto import Ticket, TicketSystemDTO
from src.core.context import SYSTEM_ACTOR, Actor
from src.core.enums import TicketSystemKind
from src.errors.exceptions import AppError, ConflictError, NotFoundError
from src.models.base import utcnow
from src.repositories.access.ticket_system_repository import TicketSystemRepository
from src.services.audit.audit_service import AuditService
from src.services.vault.vault_service import VaultService
from src.transport.tickets.https_client import HttpsClient, TicketSystemError, UnknownNumber
from src.transport.tickets.remedy import Remedy
from src.transport.tickets.servicenow import ServiceNow

logger = structlog.get_logger(__name__)

TICKET_SYSTEM_SECRET = "ticket_system"
# Nothing that means something in either system's query language.
_NUMBER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}")
_HOLD = timedelta(minutes=5)
_WAITS = [timedelta(minutes=m) for m in (1, 5, 30, 120, 480, 960)]


class InvalidTicketSystem(AppError):
    status_code = 422
    code = "invalid_ticket_system"


class InvalidTicket(AppError):
    status_code = 422
    code = "invalid_ticket"


class TicketSystemUnavailable(AppError):
    status_code = 503
    code = "ticket_system_unavailable"


def _login(name: str | None) -> str:
    r"""``CORP\ali`` and ``ali`` are the same person."""
    return (name or "").rpartition("\\")[2].strip().lower()


class TicketSystemService:
    def __init__(
        self,
        repo: TicketSystemRepository,
        vault: VaultService,
        audit: AuditService,
        email_of: Callable[[uuid.UUID], Awaitable[str | None]],
    ) -> None:
        self._repo = repo
        self._vault = vault
        self._audit = audit
        self._email_of = email_of

    # ── Keeping them ──

    async def systems(self) -> list[TicketSystemDTO]:
        return await self._repo.systems()

    async def get(self, system_id: uuid.UUID) -> TicketSystemDTO:
        system = await self._repo.system(system_id)
        if system is None:
            raise NotFoundError("Ticket system not found")
        return system

    async def save(
        self, actor: Actor, system_id: uuid.UUID | None, values: dict[str, Any]
    ) -> TicketSystemDTO:
        """``password``: a new one, or None to keep the one there is."""
        current = await self.get(system_id) if system_id else None
        password = values.pop("password")
        values["url"] = values["url"].rstrip("/")
        values["ca_pem"] = (values.get("ca_pem") or "").strip() or None
        if values["kind"] != TicketSystemKind.REMEDY:
            values["forms"] = []
        try:
            HttpsClient(values["url"], values["ca_pem"]).context()
        except TicketSystemError as exc:
            raise InvalidTicketSystem(str(exc)) from exc
        if current is None and not password:
            raise InvalidTicketSystem("Give the password PAMX signs in with")
        if (
            current
            and not password
            and any(values[f] != getattr(current, f) for f in ("url", "username", "ca_pem", "kind"))
        ):
            # Or whoever may edit this could have the stored password sent to them.
            raise InvalidTicketSystem("Give the password again when the address or login changes")
        saved = await self._repo.save(system_id, {**values, "last_problem": None})
        if password:
            await self._vault.shred(TICKET_SYSTEM_SECRET, [saved])
            version = (current.secret_version if current else 0) + 1
            await self._vault.store(
                owner_type=TICKET_SYSTEM_SECRET,
                owner_id=saved,
                version=version,
                plaintext=password,
                created_by=actor.id,
            )
            await self._repo.save(saved, {"secret_version": version})
        system = await self.get(saved)
        await self._record(
            actor,
            "ticket_system.update" if system_id else "ticket_system.create",
            system,
            kind=system.kind,
            url=system.url,
            username=system.username,
            password_changed=bool(password),
            enabled=system.enabled,
            assigned_only=system.assigned_only,
            write_notes=system.write_notes,
        )
        return system

    async def delete(self, actor: Actor, system_id: uuid.UUID) -> None:
        system = await self.get(system_id)
        if system.folders:
            raise ConflictError(f"{system.folders} folders ask {system.name} for tickets")
        await self._vault.shred(TICKET_SYSTEM_SECRET, [system_id])
        await self._repo.delete(system_id)
        await self._record(actor, "ticket_system.delete", system)

    async def _record(
        self, actor: Actor, action: str, system: TicketSystemDTO, /, **details
    ) -> None:
        await self._audit.record(
            actor,
            action,
            object_type="ticket_system",
            object_id=system.id,
            details={"name": system.name, **details},
        )
        await self._repo.commit()

    # ── Asking them ──

    async def _open(self, system: TicketSystemDTO) -> ServiceNow | Remedy:
        password = await self._vault.read(
            owner_type=TICKET_SYSTEM_SECRET, owner_id=system.id, version=system.secret_version
        )
        await self._repo.rollback()  # no transaction stays open while the other side answers
        http = HttpsClient(system.url, system.ca_pem)
        if system.kind == TicketSystemKind.REMEDY:
            return Remedy(http, system.username, password, system.forms)
        return ServiceNow(http, system.username, password)

    async def look_up(self, system_id: uuid.UUID, number: str) -> Ticket | None:
        """What the system says about a ticket, for whoever sets it up."""
        system = await self.get(system_id)
        return await self._find(system, number.strip())

    async def _find(self, system: TicketSystemDTO, number: str) -> Ticket | None:
        if not _NUMBER.fullmatch(number):
            raise InvalidTicket("A ticket number has letters, digits, - and _ only")
        problem = None
        try:
            async with await self._open(system) as there:
                return await there.find(number)
        except UnknownNumber as exc:
            raise InvalidTicket(str(exc)) from exc
        except TicketSystemError as exc:
            problem = str(exc)
            raise TicketSystemUnavailable(
                f"The ticket could not be checked in {system.name}: {problem}"
            ) from exc
        finally:
            await self._repo.checked(system.id, problem, utcnow())
            await self._repo.commit()

    async def check(self, actor: Actor, system_id: uuid.UUID, number: str) -> str:
        """The ticket's number as its system writes it, if it is good for this person."""
        system = await self.get(system_id)
        if not system.enabled:
            return number
        ticket = await self._find(system, number)
        if ticket is None:
            raise InvalidTicket(f"{system.name} has no ticket {number}")
        if not ticket.open:
            state = f" ({ticket.state})" if ticket.state else ""
            raise InvalidTicket(f"Ticket {ticket.number} is not open{state}")
        if system.assigned_only:
            mine = {_login(actor.username), _login(await self._email_of(actor.id))} - {""}
            if _login(ticket.assignee) not in mine:
                raise InvalidTicket(f"Ticket {ticket.number} is not assigned to you")
        return ticket.number

    # ── Writing on tickets ──

    async def note(self, system_id: uuid.UUID | None, ticket: str | None, body: str) -> None:
        """Queued in the caller's transaction."""
        if system_id is None or not ticket:
            return
        system = await self._repo.system(system_id)
        if system and system.enabled and system.write_notes:
            await self._repo.add_note(system_id, ticket, f"PAMX: {body}"[:3000])

    async def write_next(self) -> bool:
        """Write one note that is due; False when there is none."""
        note = await self._repo.take_note(utcnow(), _HOLD)
        await self._repo.commit()
        if note is None:
            return False
        system = await self._repo.system(note.system_id)
        if system is None:
            return True
        problem, again = None, False
        try:
            async with await self._open(system) as there:
                ticket = await there.find(note.ticket)
                if ticket is None:
                    problem = "the ticket is gone"
                else:
                    await there.note(ticket, note.body)
        except TicketSystemError as exc:
            problem, again = str(exc), note.attempts <= len(_WAITS)
        except Exception as exc:
            logger.exception("ticket_note_failed", system=system.name)
            problem = f"It stopped unexpectedly ({type(exc).__name__})"
        await self._repo.rollback()
        shown = f"Writing on {note.ticket}: {problem}" if problem else None
        await self._repo.checked(system.id, shown, utcnow())
        if again:
            await self._repo.retry_note(note.id, utcnow() + _WAITS[note.attempts - 1])
        else:
            await self._repo.drop_note(note.id)
        if problem and not again:
            await self._audit.record(
                SYSTEM_ACTOR,
                "ticket_system.note_failed",
                object_type="ticket_system",
                object_id=system.id,
                outcome="failure",
                details={"name": system.name, "ticket": note.ticket, "problem": problem},
            )
        await self._repo.commit()
        return True
