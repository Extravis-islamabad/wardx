"""The few calls of VMware's web services PAMX needs, over HTTPS with the pinned certificate."""

from __future__ import annotations

import ssl
from xml.etree import ElementTree
from xml.sax.saxutils import escape, quoteattr

from src.transport.pinned_http import Answer, Lost, PinnedHttp

__all__ = ["EsxiApi", "Fault", "Lost"]

_XSI = "{http://www.w3.org/2001/XMLSchema-instance}type"
_ENVELOPE = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/">'
    "<soapenv:Body>{}</soapenv:Body></soapenv:Envelope>"
)
Args = list[tuple[str, "str | bool | Args"]]


class Fault(Exception):
    """The host said no; ``kind`` is its own name for why (InvalidLogin, NoPermission, ...)."""

    def __init__(self, kind: str, message: str) -> None:
        super().__init__(message or kind)
        self.kind = kind


def fields(args: Args) -> str:
    out = []
    for name, value in args:
        if isinstance(value, bool):
            value = str(value).lower()
        inside = fields(value) if isinstance(value, list) else escape(value)
        out.append(f"<{name}>{inside}</{name}>")
    return "".join(out)


def tree(data: bytes) -> ElementTree.Element:
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise ElementTree.ParseError("a document type is not allowed")
    root = ElementTree.fromstring(data)  # noqa: S314 - no document types, from a pinned host
    for node in root.iter():
        node.tag = node.tag.rpartition("}")[2]
    return root


def reply(answer: Answer) -> ElementTree.Element:
    """What a SOAP service of VMware said. Fault, Lost."""
    try:
        root = tree(answer.body)
    except ElementTree.ParseError as exc:
        sent = answer.status not in (502, 503)
        raise Lost(f"it did not answer as VMware does ({answer.status})", sent=sent) from exc
    fault = root.find(".//Fault")
    if fault is not None:
        detail = fault.find("detail/*")
        named = detail.get(_XSI) or detail.tag if detail is not None else "Fault"
        said = (fault.findtext("faultstring") or "").strip()
        raise Fault(named.rpartition(":")[2].removesuffix("Fault"), said[:300])
    return root


class EsxiApi:
    def __init__(
        self, host: str, port: int, context: ssl.SSLContext, *, connect: float, read: float
    ) -> None:
        self._http = PinnedHttp(host, port, context, connect=connect, read=read)
        self._cookie: str | None = None

    async def call(
        self, method: str, this: tuple[str, str], args: Args, *, version: str = "6.5"
    ) -> ElementTree.Element:
        """The answer's body. ``this``: the managed object's type and id. Fault, Lost."""
        kind, ident = this
        body = (
            f'<{method} xmlns="urn:vim25"><_this type={quoteattr(kind)}>{escape(ident)}</_this>'
            f"{fields(args)}</{method}>"
        )
        return await self._post(_ENVELOPE.format(body), version)

    async def _post(self, text: str, version: str) -> ElementTree.Element:
        headers = {
            "Content-Type": "text/xml; charset=utf-8",
            "SOAPAction": f'"urn:vim25/{version}"',
        }
        if self._cookie:
            headers["Cookie"] = self._cookie
        answer = await self._http.send("POST", "/sdk", headers, text.encode())
        if answer.cookies:
            self._cookie = answer.cookies[0]
        return reply(answer)

    async def close(self) -> None:
        await self._http.close()
