"""Notifications by e-mail, through a mail server made with somebody else's library."""

from __future__ import annotations

import asyncio
import email
import email.policy
import uuid

import pytest
from aiosmtpd.smtp import SMTP, AuthResult, LoginPassword

from src.dependencies.mail import send_mail
from src.transport import webhook
from tests.integration.approvals_support import run_sql
from tests.integration.safes_support import me, tag
from tests.tls_support import make_cert, server_context

pytestmark = pytest.mark.asyncio(loop_scope="session")

LOGIN = ("pamx", "mail-password-1")  # gitleaks:allow


class MailBox:
    """Keeps what is sent; ``says`` is its answer to the next recipients."""

    def __init__(self, how: str) -> None:
        self.how, self.cert = how, make_cert("127.0.0.1")
        self.mails: list[tuple[str, email.message.EmailMessage]] = []
        self.says: str | None = None

    async def __aenter__(self) -> MailBox:
        tls = server_context(self.cert)
        options = {
            "authenticator": self._login,
            "auth_required": self.how != "none",
            "auth_require_tls": self.how == "starttls",
            "tls_context": tls if self.how == "starttls" else None,
            "require_starttls": self.how == "starttls",
        }
        self._server = await asyncio.get_running_loop().create_server(
            lambda: SMTP(self, **options),
            "127.0.0.1",
            0,
            ssl=tls if self.how == "tls" else None,
        )
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *_) -> None:
        self._server.close()

    def _login(self, server, session, envelope, mechanism, data) -> AuthResult:
        good = isinstance(data, LoginPassword) and (data.login, data.password) == tuple(
            x.encode() for x in LOGIN
        )
        return AuthResult(success=good, handled=False)

    async def handle_RCPT(self, server, session, envelope, address, options) -> str:  # noqa: N802
        if self.says:
            return self.says
        envelope.rcpt_tos.append(address)
        return "250 OK"

    async def handle_DATA(self, server, session, envelope) -> str:  # noqa: N802
        parsed = email.message_from_bytes(envelope.content, policy=email.policy.default)
        self.mails.append((envelope.rcpt_tos[0], parsed))
        return "250 OK"


@pytest.fixture(autouse=True)
async def clean(app, monkeypatch):
    monkeypatch.setattr(webhook, "refused", lambda _: False)
    yield
    await run_sql("DELETE FROM notify.mail_server")
    await run_sql("UPDATE notify.notifications SET mail_next_at = NULL")


async def save(client, admin, box, expect=200, **body) -> dict:
    shape = {
        "host": "127.0.0.1",
        "port": box.port,
        "security": box.how,
        "from_address": "pamx@example.com",
        "console_url": "https://pamx.example/",
    }
    if box.how != "none":
        login = {"username": LOGIN[0], "password": LOGIN[1], "ca_pem": box.cert.cert_pem}
        shape |= login
    resp = await client.put("/mail-server", headers=admin, json={**shape, **body})
    assert resp.status_code == expect, resp.text
    return resp.json().get("data") or resp.json()["error"]


async def someone(client, make_user) -> tuple[dict, str, str]:
    """(headers, id, address)."""
    name = f"mail-{tag()}"
    headers = await make_user(name)
    who = (await me(client, headers))["id"]
    address = f"{name}@example.com"
    await run_sql(f"UPDATE iam.users SET email = '{address}' WHERE id = '{who}'")  # noqa: S608
    return headers, who, address


async def tell(app, who: str, title: str, body: str | None = None, kind="request.approved") -> None:
    from src.core.tenant import DEFAULT_TENANT
    from src.repositories.notify.notification_repository import NotificationRepository

    async with DEFAULT_TENANT.session_factory()() as session:
        repo = NotificationRepository(session)
        await repo.add_many([uuid.UUID(who)], {"kind": kind, "title": title, "body": body})
        await repo.commit()


async def due() -> None:
    await run_sql(
        "UPDATE notify.notifications SET mail_next_at = NOW() WHERE mail_next_at IS NOT NULL"
    )


@pytest.mark.parametrize("how", ["starttls", "tls", "none"])
async def test_what_rings_is_mailed(app, client, admin, make_user, how):
    headers, who, address = await someone(client, make_user)
    async with MailBox(how) as box:
        shown = await save(client, admin, box)
        assert "password" not in shown
        await tell(app, who, "Approved: root\non db1", "Good <b>luck</b>\nand bye")
        assert await send_mail() == 1 and await send_mail() == 0
    [(to, message)] = box.mails
    assert to == address and message["From"] == "PAMX <pamx@example.com>"
    assert message["Subject"] == "PAMX: Approved: root on db1"
    assert message["Auto-Submitted"] == "auto-generated"
    text = message.get_body(("plain",)).get_content().replace("\r\n", "\n")
    assert "Good <b>luck</b>\nand bye" in text and "https://pamx.example\n" in text
    page = message.get_body(("html",)).get_content()
    assert "&lt;b&gt;luck" in page and 'href="https://pamx.example"' in page
    assert (await client.get("/mail-preferences", headers=headers)).json()["data"][
        "address"
    ] == address


async def test_one_message_for_what_came_together(app, client, admin, make_user):
    _, who, _ = await someone(client, make_user)
    async with MailBox("none") as box:
        await save(client, admin, box, brief=False)
        for number in range(3):
            await tell(app, who, f"Thing {number}")
        await send_mail()
        assert [m["Subject"] for _, m in box.mails] == ["PAMX: 3 notifications"]
        await save(client, admin, box, brief=True)
        await tell(app, who, "Secret project")
        await send_mail()
        assert "Secret project" not in box.mails[-1][1].as_string()


async def test_read_unwanted_or_without_an_address(app, client, admin, make_user):
    headers, who, _ = await someone(client, make_user)
    plain = await make_user(f"mail-{tag()}")
    nowhere = (await me(client, plain))["id"]
    async with MailBox("none") as box:
        await tell(app, who, "Before there was a server")
        await save(client, admin, box)
        await tell(app, nowhere, "No address")
        await tell(app, who, "Read by then")
        await run_sql(f"UPDATE notify.notifications SET read_at = NOW() WHERE user_id = '{who}'")  # noqa: S608
        body = {"to_decide": True, "my_requests": False, "reports": True, "events": True}
        done = await client.put("/mail-preferences", headers=headers, json=body)
        assert done.json()["data"]["my_requests"] is False
        await tell(app, who, "Not wanted")
        await tell(app, who, "Wanted", kind="request.pending")
        await send_mail()
        assert [m["Subject"] for _, m in box.mails] == ["PAMX: Wanted"]


async def test_a_server_that_is_away_or_refuses(app, client, admin, make_user):
    _, who, _ = await someone(client, make_user)

    async def problem() -> str | None:
        data = (await client.get("/mail-server", headers=admin)).json()["data"]
        return data["last_problem"]

    async with MailBox("starttls") as box:
        await save(client, admin, box)
        box.says = "451 Later"
        await tell(app, who, "Patience")
        assert await send_mail() == 0
        assert "no mail at the moment" in await problem()
        assert await send_mail() == 0 and not box.mails  # not at once again
        box.says = None
        await due()
        assert await send_mail() == 1 and await problem() is None

        # An address the server does not know is not tried again.
        box.says = "550 No such user"
        await tell(app, who, "Nobody")
        assert await send_mail() == 1 and "refused the address" in await problem()
        box.says = None
        await due()
        assert await send_mail() == 0 and len(box.mails) == 1


async def test_settings_are_checked(client, admin, make_user):
    async with MailBox("starttls") as box:
        await save(client, admin, box, 422, password=None)
        await save(client, admin, box, 422, security="none")  # a login in the clear
        await save(client, admin, box, 422, from_address="nobody")
        await save(client, admin, box, 422, ca_pem="nonsense")
        await save(client, admin, box)
        await save(client, admin, box, password=None, from_name="Vault")
        await save(client, admin, box, 422, password=None, host="mail.example.com")

        async def test() -> tuple[int, str]:
            resp = await client.post("/mail-server/test", headers=admin)
            body = resp.json()
            return resp.status_code, body.get("message") or body["error"]["message"]

        await run_sql("UPDATE iam.users SET email = NULL WHERE username = 'admin'")
        assert (await test())[0] == 422
        await run_sql("UPDATE iam.users SET email = 'admin@example.com' WHERE username = 'admin'")
        assert await test() == (200, "Sent to admin@example.com")
        await save(client, admin, box, password="wrong")
        assert "did not accept the login" in (await test())[1]
        await save(client, admin, box, ca_pem=None)
        assert "not trusted" in (await test())[1]
        await run_sql("UPDATE iam.users SET email = NULL WHERE username = 'admin'")
    user = await make_user(f"mail-{tag()}")
    assert (await client.get("/mail-server", headers=user)).status_code == 403
    assert (await client.delete("/mail-server", headers=admin)).status_code == 200
    assert (await client.get("/mail-server", headers=admin)).json()["data"] is None
