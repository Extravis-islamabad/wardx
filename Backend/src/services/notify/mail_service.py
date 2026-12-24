"""Notifications by e-mail.

Everything that rings the bell in PAMX can also be mailed; the notification stays the original.
What someone has read in PAMX by then is not mailed any more, and what came together goes in
one message. A server that is away is tried again for a day.
"""

from __future__ import annotations

import html
import uuid
from datetime import timedelta
from email.headerregistry import Address
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from typing import Any
from urllib.parse import urlsplit

import structlog

from src.contracts.dto.notify.mail_dto import TOPICS, DueMailDTO, MailServerDTO
from src.core.context import Actor
from src.errors.exceptions import AppError, NotFoundError
from src.models.base import utcnow
from src.repositories.identity.user_repository import UserRepository
from src.repositories.notify.mail_repository import MailRepository
from src.services.audit.audit_service import AuditService
from src.services.vault.vault_service import VaultService
from src.transport import mail

logger = structlog.get_logger(__name__)

SECRET = "mail_server"
_HOLD = timedelta(minutes=5)
_TOO_OLD = timedelta(days=1)
_LONGEST_WAIT = 60  # minutes
_WHERE = ("host", "port", "username", "security", "ca_pem")


class InvalidMailServer(AppError):
    status_code = 422
    code = "invalid_mail_server"


def _line(text: str) -> str:
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


def compose(server: MailServerDTO, to: str, notices: list[tuple[str, str | None]]) -> EmailMessage:
    if server.brief:
        subject = "Something in PAMX needs your attention"
        notices = [("Open PAMX to see what is new.", None)]
    elif len(notices) == 1:
        subject = f"PAMX: {_line(notices[0][0])}"
    else:
        subject = f"PAMX: {len(notices)} notifications"
    why = "You can choose what PAMX mails you there, under Your security."
    text = "\n\n".join(title + (f"\n{body}" if body else "") for title, body in notices)
    blocks = "".join(
        f'<p style="margin:0 0 16px"><b>{html.escape(title)}</b>'
        + (f'<br><span style="white-space:pre-line">{html.escape(body)}</span>' if body else "")
        + "</p>"
        for title, body in notices
    )
    link = html.escape(server.console_url, quote=True)
    message = EmailMessage()
    message["Subject"] = subject[:200]
    message["From"] = Address(server.from_name, addr_spec=server.from_address)
    message["To"] = Address(addr_spec=to)
    message["Date"] = format_datetime(utcnow())
    message["Message-ID"] = make_msgid(domain=server.from_address.rpartition("@")[2])
    # So that nobody's out-of-office note answers.
    message["Auto-Submitted"] = "auto-generated"
    message.set_content(f"{text}\n\n{server.console_url}\n\n--\n{why}\n")
    message.add_alternative(
        '<div style="font:14px/1.5 sans-serif;color:#222;max-width:600px">'
        f'{blocks}<p><a href="{link}" style="background:#3d2580;color:#fff;padding:8px 16px;'
        f'border-radius:4px;text-decoration:none">Open PAMX</a></p>'
        f'<p style="color:#777;font-size:12px">{why}</p></div>',
        subtype="html",
    )
    return message


class MailService:
    def __init__(
        self,
        repo: MailRepository,
        users: UserRepository,
        vault: VaultService,
        audit: AuditService,
    ) -> None:
        self._repo = repo
        self._users = users
        self._vault = vault
        self._audit = audit

    # ── The server ──

    async def server(self) -> MailServerDTO | None:
        return await self._repo.server()

    async def save(self, actor: Actor, values: dict[str, Any]) -> MailServerDTO:
        """``password``: a new one, or None to keep the one there is."""
        current = await self._repo.server()
        password = values.pop("password", None)
        self._check(values)
        if not values["username"]:
            password = None
        elif not password and (
            current is None
            or not current.username
            or any(values[f] != getattr(current, f) for f in _WHERE)
        ):
            # Or whoever may edit this could have the stored password sent to them.
            raise InvalidMailServer("Give the password" + (" again" if current else ""))
        if current is None:
            saved = await self._repo.create(values)
        else:
            saved = current.id
            await self._repo.update({**values, "last_problem": None, "last_problem_at": None})
        if password or not values["username"]:
            await self._vault.shred(SECRET, [saved])
        if password:
            version = (current.secret_version if current else 0) + 1
            await self._vault.store(
                owner_type=SECRET,
                owner_id=saved,
                version=version,
                plaintext=password,
                created_by=actor.id,
            )
            await self._repo.update({"secret_version": version})
        shown = {k: v for k, v in values.items() if k != "ca_pem"}
        await self._record(actor, "mail_server.save", saved, **shown, new_password=bool(password))
        return await self._repo.server()

    @staticmethod
    def _check(values: dict[str, Any]) -> None:
        values["console_url"] = values["console_url"].rstrip("/")
        if urlsplit(values["console_url"]).scheme not in ("http", "https"):
            raise InvalidMailServer("The console's address starts with https:// or http://")
        if values["security"] == "none":
            values["ca_pem"] = None
            if values["username"]:
                raise InvalidMailServer("A login needs encryption, or anyone could read it")
        try:
            Address(values["from_name"], addr_spec=values["from_address"])
            mail.Server("", 0, "tls", values["ca_pem"]).context()
        except mail.MailError as exc:
            raise InvalidMailServer(str(exc)) from exc
        except Exception as exc:  # the e-mail package raises many kinds
            raise InvalidMailServer("The sender is not an e-mail address") from exc

    async def delete(self, actor: Actor) -> None:
        server = await self._found()
        await self._vault.shred(SECRET, [server.id])
        await self._repo.delete()
        await self._record(actor, "mail_server.delete", server.id, host=server.host)

    async def test(self, actor: Actor) -> str:
        """Mail the administrator themselves; returns the address."""
        server = await self._found()
        user = await self._users.get(actor.id)
        if not user.email:
            raise InvalidMailServer("Your own user has no e-mail address. Add one under Users")
        try:
            await self._deliver(server, user.email, [("This is a test.", "E-mail works.")])
        except mail.MailError as exc:
            raise InvalidMailServer(str(exc)) from exc
        await self._repo.went(None)
        await self._repo.commit()
        return user.email

    async def _found(self) -> MailServerDTO:
        server = await self._repo.server()
        if server is None:
            raise NotFoundError("No mail server is set up")
        return server

    async def _record(self, actor: Actor, action: str, server_id: uuid.UUID, /, **details) -> None:
        await self._audit.record(
            actor, action, object_type="mail_server", object_id=server_id, details=details
        )
        await self._repo.commit()

    # ── Wishes ──

    async def wishes(self, actor: Actor) -> tuple[str | None, dict[str, bool]]:
        """The address they are mailed at (None: they are not), and what about."""
        server = await self._repo.server()
        user = await self._users.get(actor.id)
        without = await self._repo.without(actor.id)
        address = user.email if server and server.enabled else None
        return address or None, {topic: topic not in without for topic in TOPICS}

    async def wish(self, actor: Actor, wanted: dict[str, bool]) -> None:
        await self._repo.set_without(actor.id, [t for t in TOPICS if not wanted.get(t, True)])
        await self._audit.record(
            actor,
            "user.mail_preferences",
            object_type="user",
            object_id=actor.id,
            details=wanted,
        )
        await self._repo.commit()

    # ── Sending (the scheduler) ──

    async def send_next(self) -> bool:
        """Mail one person what is due for them. False when nothing is, or the server is
        away, so that the others need not find that out one by one."""
        now = utcnow()
        due = await self._repo.take(now, _HOLD, now - _TOO_OLD)
        await self._repo.commit()
        if due is None:
            return False
        server = await self._repo.server()
        user = await self._users.get(due.user_id)
        wanted = server and server.enabled and user and user.is_active and user.email
        if not (wanted and due.notices):
            await self._done(due)
            return True
        try:
            await self._deliver(server, user.email, due.notices)
        except mail.NotDelivered as exc:
            await self._repo.went(f"{user.username}: {exc}")
            await self._done(due)
            return True
        except mail.MailError as exc:
            problem = str(exc)
        except Exception as exc:
            logger.exception("mail_failed")
            await self._repo.rollback()
            problem = f"It stopped unexpectedly ({type(exc).__name__})"
        else:
            await self._repo.went(None)
            await self._done(due)
            return True
        wait = timedelta(minutes=min(2**due.attempts, _LONGEST_WAIT))
        await self._repo.went(problem)
        await self._repo.later(due.ids, utcnow() + wait)
        await self._repo.commit()
        return False

    async def _done(self, due: DueMailDTO) -> None:
        await self._repo.later(due.ids, None)
        await self._repo.commit()

    async def _deliver(
        self, server: MailServerDTO, to: str, notices: list[tuple[str, str | None]]
    ) -> None:
        password = ""
        if server.username:
            password = await self._vault.read(
                owner_type=SECRET, owner_id=server.id, version=server.secret_version
            )
        await self._repo.commit()  # no transaction stays open while the other side answers
        try:
            message = compose(server, to, notices)
        except Exception as exc:  # the e-mail package raises many kinds
            raise mail.NotDelivered(f"{to} is not an e-mail address") from exc
        await mail.send(
            mail.Server(
                server.host,
                server.port,
                server.security,
                server.ca_pem,
                server.username,
                password,
            ),
            message,
        )
