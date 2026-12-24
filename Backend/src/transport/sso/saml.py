"""Signing in with SAML 2.0, as a service provider.

Only what the provider's signature covers is read: the verifier returns the signed element,
parsed again from the signed bytes, and everything comes from there. The assertion has to be for
this PAMX, for this sign-in, and in time. Sign-ins the provider starts by itself are refused:
nothing would tie them to the browser.
"""

from __future__ import annotations

import base64
import binascii
import re
import zlib
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode, urlsplit
from xml.sax.saxutils import quoteattr

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from lxml import etree
from signxml import SignatureConfiguration, XMLVerifier
from signxml.exceptions import SignXMLException

from src.contracts.dto.identity.sso_dto import SsoPersonDTO, SsoProviderDTO
from src.transport.sso.claims import SsoError, many, one

_P = "{urn:oasis:names:tc:SAML:2.0:protocol}"
_A = "{urn:oasis:names:tc:SAML:2.0:assertion}"
_M = "{urn:oasis:names:tc:SAML:2.0:metadata}"
_DS = "{http://www.w3.org/2000/09/xmldsig#}"
_REDIRECT = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"
_POST = "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"
_BEARER = "urn:oasis:names:tc:SAML:2.0:cm:bearer"
_SUCCESS = "urn:oasis:names:tc:SAML:2.0:status:Success"
_TRANSIENT = "urn:oasis:names:tc:SAML:2.0:nameid-format:transient"
_SKEW = timedelta(seconds=90)
_LIMIT = 500_000


def _parse(data: bytes) -> etree._Element:
    if len(data) > _LIMIT:
        raise SsoError("The provider's answer is too long")
    parser = etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False,
        remove_comments=True, remove_pis=True,
    )  # fmt: skip
    try:
        root = etree.fromstring(data, parser)
    except (etree.XMLSyntaxError, ValueError) as exc:
        raise SsoError("This is not valid XML") from exc
    if root.getroottree().docinfo.doctype:
        raise SsoError("XML with a document type is refused")
    return root


def _text(element: etree._Element | None) -> str:
    return "".join(element.itertext()).strip() if element is not None else ""


def certificates(pem: str) -> list[x509.Certificate]:
    try:
        return x509.load_pem_x509_certificates(pem.encode())
    except ValueError as exc:
        raise SsoError("The provider's certificate is not a valid PEM") from exc


def sign_in_url(provider: SsoProviderDTO, state: str, request_id: str) -> str:
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    request = (
        '<samlp:AuthnRequest xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol" '
        'xmlns:saml="urn:oasis:names:tc:SAML:2.0:assertion" '
        f'ID={quoteattr(request_id)} Version="2.0" IssueInstant="{now}" '
        f"Destination={quoteattr(provider.sign_in_url)} "
        f"AssertionConsumerServiceURL={quoteattr(provider.return_url)} "
        f'ProtocolBinding="{_POST}">'
        f"<saml:Issuer>{provider.entity_id}</saml:Issuer>"
        "</samlp:AuthnRequest>"
    )
    squeezed = zlib.compress(request.encode(), wbits=-15)
    asked = {"SAMLRequest": base64.b64encode(squeezed).decode(), "RelayState": state}
    joint = "&" if urlsplit(provider.sign_in_url).query else "?"
    return provider.sign_in_url + joint + urlencode(asked)


def _signed(root: etree._Element, pem: str) -> etree._Element:
    """The part of the answer that the provider's certificate signed."""
    if root.tag != f"{_P}Response":
        raise SsoError("This is not an answer to a sign-in")
    if root.find(f"{_DS}Signature") is not None:
        where = "./"
    else:
        found = root.findall(f"{_A}Assertion")
        if len(found) != 1:
            if root.find(f"{_A}EncryptedAssertion") is not None:
                raise SsoError("The provider encrypts its assertions: switch that off for PAMX")
            code = root.find(f"{_P}Status/{_P}StatusCode")
            if code is not None and code.get("Value") != _SUCCESS:
                raise SsoError(_refusal(root))
            raise SsoError("The provider's answer has no assertion")
        if found[0].find(f"{_DS}Signature") is None:
            raise SsoError("The provider did not sign its answer")
        where = f"./{_A}Assertion/"
    config = SignatureConfiguration(location=where, expect_references=1)
    data = etree.tostring(root)
    problem: Exception | None = None
    for certificate in certificates(pem):
        try:
            result = XMLVerifier().verify(
                data, x509_cert=certificate, expect_config=config, id_attribute="ID"
            )
        except (SignXMLException, ValueError, etree.LxmlError) as exc:
            problem = exc
            continue
        if result.signed_xml is None:
            break
        return result.signed_xml
    raise SsoError("The signature is not from the provider's certificate") from problem


def _refusal(response: etree._Element) -> str:
    said = _text(response.find(f"{_P}Status/{_P}StatusMessage"))
    codes = [c.get("Value", "") for c in response.iterfind(f"{_P}Status//{_P}StatusCode")]
    why = said[:200] or (codes[-1].rpartition(":")[2] if codes else "")
    return f"The provider refused the sign-in{f': {why}' if why else ''}"


def _time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        at = datetime.fromisoformat(re.sub(r"(\.\d{6})\d+", r"\1", value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise SsoError("The assertion has a time PAMX cannot read") from exc
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _in_time(element: etree._Element, now: datetime) -> None:
    begins, ends = _time(element.get("NotBefore")), _time(element.get("NotOnOrAfter"))
    if (begins and now < begins - _SKEW) or (ends and now >= ends + _SKEW):
        raise SsoError("The assertion is not valid now. Compare the clocks of both servers")


def _meant_for_us(assertion: etree._Element, provider: SsoProviderDTO, request_id: str) -> None:
    now = datetime.now(UTC)
    if _text(assertion.find(f"{_A}Issuer")) != provider.issuer:
        raise SsoError("The assertion comes from another provider")
    conditions = assertion.find(f"{_A}Conditions")
    if conditions is None:
        raise SsoError("The assertion does not say for whom it is")
    _in_time(conditions, now)
    limits = conditions.findall(f"{_A}AudienceRestriction")
    if not limits or any(
        provider.entity_id not in [_text(a) for a in limit.iterfind(f"{_A}Audience")]
        for limit in limits
    ):
        raise SsoError(f"The assertion is not for {provider.entity_id}")
    for confirmation in assertion.iterfind(f"{_A}Subject/{_A}SubjectConfirmation"):
        data = confirmation.find(f"{_A}SubjectConfirmationData")
        if confirmation.get("Method") != _BEARER or data is None:
            continue
        if data.get("InResponseTo") == request_id and data.get("Recipient") == provider.return_url:
            if data.get("NotOnOrAfter") is None:
                raise SsoError("The assertion does not end")
            _in_time(data, now)
            return
    raise SsoError("The assertion belongs to another sign-in")


def person(provider: SsoProviderDTO, answer: str, request_id: str) -> SsoPersonDTO:
    """Who signed in, from the form the provider had the browser post."""
    try:
        data = base64.b64decode("".join(answer.split()), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise SsoError("The provider's answer cannot be read") from exc
    signed = _signed(_parse(data), provider.certificates or "")
    if signed.tag == f"{_P}Response":
        code = signed.find(f"{_P}Status/{_P}StatusCode")
        if code is None or code.get("Value") != _SUCCESS:
            raise SsoError(_refusal(signed))
        found = signed.findall(f"{_A}Assertion")
        if len(found) != 1:
            raise SsoError("The provider's answer has not one assertion")
        assertion = found[0]
    elif signed.tag == f"{_A}Assertion":
        assertion = signed
    else:
        raise SsoError("The provider signed something else")
    _meant_for_us(assertion, provider, request_id)
    name_id = assertion.find(f"{_A}Subject/{_A}NameID")
    said: dict[str, list[str]] = {}
    for attribute in assertion.iterfind(f"{_A}AttributeStatement/{_A}Attribute"):
        values = [_text(v) for v in attribute.iterfind(f"{_A}AttributeValue")]
        for name in {attribute.get("Name"), attribute.get("FriendlyName")} - {None}:
            said.setdefault(name, []).extend(values)
    username = one(said, provider.claim_username) if provider.claim_username else _text(name_id)
    if not username:
        raise SsoError(f"The provider sent no {provider.claim_username or 'NameID'}")
    # A transient NameID is new at every sign-in: then the name is all there is.
    lasting = name_id is not None and name_id.get("Format") != _TRANSIENT and _text(name_id)
    return SsoPersonDTO(
        subject=lasting or username,
        username=username,
        email=one(said, provider.claim_email),
        full_name=one(said, provider.claim_name),
        groups=many(said, provider.claim_groups),
    )


def read_metadata(xml: str) -> dict[str, str]:
    """What a provider's metadata file says: its entity ID, address and certificates."""
    root = _parse(xml.strip().encode())
    found = (
        [root] if root.tag == f"{_M}EntityDescriptor" else root.findall(f".//{_M}EntityDescriptor")
    )
    for entity in found:
        idp = entity.find(f"{_M}IDPSSODescriptor")
        if idp is None:
            continue
        address = next(
            (
                s.get("Location", "")
                for s in idp.iterfind(f"{_M}SingleSignOnService")
                if s.get("Binding") == _REDIRECT
            ),
            "",
        )
        pems = []
        for key in idp.iterfind(f"{_M}KeyDescriptor"):
            if key.get("use") == "encryption":
                continue
            for held in key.iterfind(f".//{_DS}X509Certificate"):
                try:
                    der = base64.b64decode("".join(_text(held).split()))
                    certificate = x509.load_der_x509_certificate(der)
                except (binascii.Error, ValueError) as exc:
                    raise SsoError("A certificate in the metadata cannot be read") from exc
                pems.append(certificate.public_bytes(serialization.Encoding.PEM).decode())
        if not address or not pems:
            raise SsoError("The metadata has no redirect address or no signing certificate")
        return {
            "issuer": entity.get("entityID", ""),
            "sign_in_url": address,
            "certificates": "".join(dict.fromkeys(pems)),
        }
    raise SsoError("This is not the metadata of an identity provider")
