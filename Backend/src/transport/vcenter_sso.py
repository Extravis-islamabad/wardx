"""The calls of vCenter Single Sign-On PAMX needs: a token from its Security Token Service for a
name and a password, and with it the administration of its users. As in VMware's govmomi
(packages sts and ssoadmin)."""

from __future__ import annotations

import re
import ssl
from datetime import UTC, datetime, timedelta
from urllib.parse import quote
from uuid import uuid4
from xml.etree import ElementTree
from xml.sax.saxutils import escape, quoteattr

from src.transport.esxi_api import Args, Fault, fields, reply
from src.transport.pinned_http import Lost, PinnedHttp

_OASIS = "http://docs.oasis-open.org"
_WSSE = f"{_OASIS}/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
_WSU = f"{_OASIS}/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd"
_TRUST = f"{_OASIS}/ws-sx/ws-trust/200512"
_SAML = "urn:oasis:names:tc:SAML:2.0:assertion"
_ENVELOPE = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/">'
    "<soapenv:Header>{}</soapenv:Header><soapenv:Body>{}</soapenv:Body></soapenv:Envelope>"
)
# As it came, to the byte: it is signed.
_TOKEN = re.compile(
    rb"<(?:\w+:)?RequestedSecurityToken[^>]*>\s*(<.*?)\s*</(?:\w+:)?Requested", re.S
)
_ROOT = ("SsoAdminServiceInstance", "SsoAdminServiceInstance")


def _time(at: datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _security(inside: str) -> str:
    now = datetime.now(UTC)
    return (
        f'<wsse:Security xmlns:wsse="{_WSSE}" xmlns:wsu="{_WSU}">'
        f'<wsu:Timestamp wsu:Id="_{uuid4()}"><wsu:Created>{_time(now)}</wsu:Created>'
        f"<wsu:Expires>{_time(now + timedelta(minutes=1))}</wsu:Expires></wsu:Timestamp>"
        f"{inside}</wsse:Security>"
    )


class VcenterSso:
    """``domain``: Single Sign-On's own, like vsphere.local."""

    def __init__(
        self,
        host: str,
        port: int,
        context: ssl.SSLContext,
        domain: str,
        *,
        connect: float,
        read: float,
    ) -> None:
        self._http = PinnedHttp(host, port, context, connect=connect, read=read)
        self._domain = domain
        self._cookie: str | None = None
        self._token = ""
        self.services: dict[str, tuple[str, str]] = {}

    async def token(self, username: str, password: str) -> None:
        """Prove the name and password. Fault, Lost."""
        now = datetime.now(UTC)
        who = _security(
            f"<wsse:UsernameToken><wsse:Username>{escape(username)}</wsse:Username>"
            f"<wsse:Password>{escape(password)}</wsse:Password></wsse:UsernameToken>"
        )
        asked = (
            f'<RequestSecurityToken xmlns="{_TRUST}"><TokenType>{_SAML}</TokenType>'
            f"<RequestType>{_TRUST}/Issue</RequestType>"
            f'<Lifetime><wsu:Created xmlns:wsu="{_WSU}">{_time(now)}</wsu:Created>'
            f'<wsu:Expires xmlns:wsu="{_WSU}">{_time(now + timedelta(minutes=5))}</wsu:Expires>'
            '</Lifetime><Renewing Allow="false" OK="false"></Renewing>'
            f"<Delegatable>false</Delegatable><KeyType>{_TRUST}/Bearer</KeyType>"
            "<SignatureAlgorithm>http://www.w3.org/2001/04/xmldsig-more#rsa-sha256"
            "</SignatureAlgorithm></RequestSecurityToken>"
        )
        answer = await self._http.send(
            "POST",
            f"/sts/STSService/{quote(self._domain)}",
            {
                "Content-Type": "text/xml; charset=utf-8",
                "SOAPAction": f'"{_TRUST}/RST/Issue"',
            },
            _ENVELOPE.format(who, asked).encode(),
        )
        reply(answer)
        found = _TOKEN.search(answer.body)
        if not found:
            raise Lost("it gave no token", sent=True)
        self._token = found[1].decode()

    async def sign_in(self) -> None:
        """Open a session for administration with the token. Fault, Lost."""
        content = await self.call("SsoAdminServiceInstance", _ROOT, [])
        self.services = {
            node.tag: (node.get("type") or "", node.text or "")
            for node in content.findall(".//returnval/*")
        }
        if not {"sessionManager", "principalManagementService"} <= self.services.keys():
            raise Fault("NoVcenter", "it does not offer the administration of users")
        await self.call("Login", self.services["sessionManager"], [], _security(self._token))

    async def call(
        self, method: str, this: tuple[str, str], args: Args, header: str = ""
    ) -> ElementTree.Element:
        kind, ident = this
        body = (
            f'<{method} xmlns="urn:sso"><_this type={quoteattr(kind)}>{escape(ident)}</_this>'
            f"{fields(args)}</{method}>"
        )
        headers = {
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": '"urn:sso/version2"',
        }
        if self._cookie:
            headers["Cookie"] = self._cookie
        answer = await self._http.send(
            "POST",
            f"/sso-adminserver/sdk/{quote(self._domain)}",
            headers,
            _ENVELOPE.format(header, body).encode(),
        )
        if answer.cookies:
            self._cookie = answer.cookies[0]
        return reply(answer)

    async def close(self) -> None:
        if self._cookie and self.services:
            try:
                await self.call("Logout", self.services["sessionManager"], [])
            except (Fault, Lost):
                pass  # it ends by itself
        await self._http.close()
