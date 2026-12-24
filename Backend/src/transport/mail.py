"""Sending e-mail (SMTP) through a server an administrator gave.

The certificate is always checked. The host is resolved once and connected to by that address.
Where STARTTLS was asked for, nothing is sent without it.
"""

from __future__ import annotations

import asyncio
import smtplib
import socket
import ssl
from dataclasses import dataclass
from email.message import EmailMessage

from src.transport import webhook

TIMEOUT = 20.0


class MailError(Exception):
    """The server could not be used; user-facing."""


class NotDelivered(MailError):
    """The server works, but does not take mail for this address."""


@dataclass(frozen=True)
class Server:
    host: str
    port: int
    security: str
    ca_pem: str | None = None
    username: str = ""
    password: str = ""

    def context(self) -> ssl.SSLContext:
        try:
            return ssl.create_default_context(cadata=self.ca_pem or None)
        except (ssl.SSLError, ValueError) as exc:
            raise MailError("The certificate authority is not a valid PEM") from exc


class _At(smtplib.SMTP):
    """Connects to an address resolved before; the name stays the one that was given."""

    address = ""

    def _get_socket(self, host, port, timeout):
        return socket.create_connection((self.address, port), timeout)


class _TlsAt(smtplib.SMTP_SSL, _At):
    pass


def _send(server: Server, address: str, message: EmailMessage) -> None:
    context = server.context()
    options = {"timeout": TIMEOUT, "local_hostname": socket.gethostname()}
    smtp = _TlsAt(context=context, **options) if server.security == "tls" else _At(**options)
    smtp.address = address
    smtp._host = server.host  # what TLS compares the certificate with
    try:
        smtp.connect(server.host, server.port)
        if server.security == "starttls":
            smtp.starttls(context=context)
        if server.username:
            smtp.login(server.username, server.password)
        smtp.send_message(message)
        smtp.quit()
    finally:
        smtp.close()


async def send(server: Server, message: EmailMessage) -> None:
    host = server.host
    try:
        address = await webhook.resolve(host, server.port)
        await asyncio.to_thread(_send, server, address, message)
    except webhook.WebhookError as exc:
        raise MailError(str(exc)) from exc
    except smtplib.SMTPRecipientsRefused as exc:
        code, said = next(iter(exc.recipients.values()))
        if 400 <= code < 500:
            raise MailError(f"{host} takes no mail at the moment ({code})") from exc
        raise NotDelivered(f"{host} refused the address: {code} {_text(said)}") from exc
    except smtplib.SMTPAuthenticationError as exc:
        raise MailError(f"{host} did not accept the login: {exc.smtp_code}") from exc
    except smtplib.SMTPNotSupportedError as exc:
        raise MailError(f"{host} offers no STARTTLS or no login") from exc
    except smtplib.SMTPResponseException as exc:
        raise MailError(f"{host} said {exc.smtp_code} {_text(exc.smtp_error)}") from exc
    except ssl.SSLCertVerificationError as exc:
        raise MailError(f"The certificate of {host} is not trusted") from exc
    except (OSError, smtplib.SMTPException) as exc:
        raise MailError(
            f"{host}:{server.port} could not be reached ({type(exc).__name__})"
        ) from exc


def _text(said: bytes | str) -> str:
    text = said.decode("utf-8", "replace") if isinstance(said, bytes) else said
    return " ".join(text.split())[:200]
