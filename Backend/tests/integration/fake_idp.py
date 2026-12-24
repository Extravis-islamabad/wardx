"""Identity providers on this machine: one OpenID Connect server, one SAML signer."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import time
import uuid
import zlib
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, parse_qsl, urlsplit

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from lxml import etree
from signxml import XMLSigner, methods

from tests.tls_support import make_cert, server_context

CLIENT = ("pamx-client", "client-secret-1")  # gitleaks:allow


class FakeOidc:
    """Discovery, keys, token and user info. ``claims`` is who signs in next."""

    def __init__(self) -> None:
        self.cert = make_cert("127.0.0.1")
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.claims: dict = {}
        self.userinfo: dict = {}
        self.codes: dict[str, dict] = {}
        self.sign_with = None  # another key than the published one
        self.calls: list[str] = []

    async def __aenter__(self) -> FakeOidc:
        self._server = await asyncio.start_server(
            self._serve, "127.0.0.1", 0, ssl=server_context(self.cert)
        )
        self.url = f"https://127.0.0.1:{self._server.sockets[0].getsockname()[1]}"
        return self

    async def __aexit__(self, *_) -> None:
        self._server.close()

    def approve(self, address: str) -> dict[str, str]:
        """What the browser brings back after the person signed in there."""
        asked = dict(parse_qsl(urlsplit(address).query))
        assert asked["code_challenge_method"] == "S256" and asked["client_id"] == CLIENT[0]
        code = uuid.uuid4().hex
        self.codes[code] = asked
        return {"code": code, "state": asked["state"]}

    async def _serve(self, reader, writer) -> None:
        head = (await reader.readuntil(b"\r\n\r\n")).decode()
        lines = head.split("\r\n")
        headers = {k.lower(): v.strip() for k, _, v in (x.partition(":") for x in lines[1:])}
        body = await reader.readexactly(int(headers.get("content-length", 0)))
        path = lines[0].split(" ")[1]
        self.calls.append(path)
        code, answer = getattr(self, "_" + path.rsplit("/", 1)[1].replace("-", "_"))(headers, body)
        data = json.dumps(answer).encode()
        writer.write(
            f"HTTP/1.1 {code} X\r\nContent-Length: {len(data)}\r\n"
            "Connection: close\r\n\r\n".encode()
            + data
        )
        await writer.drain()
        writer.close()

    def _openid_configuration(self, headers, body):
        return 200, {
            "issuer": self.url,
            "authorization_endpoint": f"{self.url}/authorize",
            "token_endpoint": f"{self.url}/token",
            "jwks_uri": f"{self.url}/keys",
            "userinfo_endpoint": f"{self.url}/userinfo",
        }

    def _keys(self, headers, body):
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.key.public_key()))
        return 200, {"keys": [{**jwk, "kid": "k1", "use": "sig"}]}

    def _token(self, headers, body):
        form = {k: v[0] for k, v in parse_qs(body.decode()).items()}
        login = base64.b64encode(":".join(CLIENT).encode()).decode()
        asked = self.codes.pop(form["code"], None)
        proof = base64.urlsafe_b64encode(hashlib.sha256(form["code_verifier"].encode()).digest())
        if (
            headers.get("authorization") != f"Basic {login}"
            or asked is None
            or asked["code_challenge"] != proof.decode().rstrip("=")
            or asked["redirect_uri"] != form["redirect_uri"]
        ):
            return 400, {"error": "invalid_grant"}
        now = int(time.time())
        claims = {
            "iss": self.url,
            "aud": CLIENT[0],
            "nonce": asked["nonce"],
            "iat": now,
            "exp": now + 300,
            **self.claims,
        }
        token = jwt.encode(claims, self.sign_with or self.key, "RS256", {"kid": "k1"})
        return 200, {"id_token": token, "access_token": "at-1", "token_type": "Bearer"}

    def _userinfo(self, headers, body):
        assert headers["authorization"] == "Bearer at-1"
        return 200, self.userinfo


class FakeSaml:
    """Answers AuthnRequests with signed assertions."""

    entity = "https://idp.example/saml"
    sign_in = "https://idp.example/sso"

    def __init__(self) -> None:
        self.cert = make_cert("idp.example")
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def certificate(self) -> str:
        """A certificate of the signing key."""
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes
        from cryptography.x509.oid import NameOID

        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "idp")])
        now = datetime.now(UTC)
        made = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(self.key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=30))
            .sign(self.key, hashes.SHA256())
        )
        return made.public_bytes(serialization.Encoding.PEM).decode()

    @staticmethod
    def asked(address: str) -> tuple[etree._Element, str]:
        """(the AuthnRequest, the RelayState)."""
        form = dict(parse_qsl(urlsplit(address).query))
        assert len(form["RelayState"]) <= 80  # SAML's own limit
        xml = zlib.decompress(base64.b64decode(form["SAMLRequest"]), wbits=-15)
        return etree.fromstring(xml), form["RelayState"]

    def answer(
        self,
        address: str,
        *,
        name="sam",
        groups=(),
        sign="Assertion",
        key=None,
        audience=None,
        recipient=None,
        answers=None,
        ends=300,
        issuer=None,
        change=None,
        name_id=None,
    ) -> dict[str, str]:
        """The form the browser posts. The keywords break one thing each."""
        request, relay = self.asked(address)
        ns = {"a": "urn:oasis:names:tc:SAML:2.0:assertion"}
        at = datetime.now(UTC)
        begins, over = (
            (at + timedelta(seconds=s)).strftime("%Y-%m-%dT%H:%M:%SZ") for s in (ends - 600, ends)
        )
        audience = audience or request.findtext("a:Issuer", namespaces=ns)
        recipient = recipient or request.get("AssertionConsumerServiceURL")
        answers = answers or request.get("ID")
        values = "".join(f"<a:AttributeValue>{g}</a:AttributeValue>" for g in groups)
        root = etree.fromstring(
            f"""<p:Response xmlns:p="urn:oasis:names:tc:SAML:2.0:protocol"
 xmlns:a="urn:oasis:names:tc:SAML:2.0:assertion" ID="_r1" Version="2.0" IssueInstant="{begins}">
<a:Issuer>{issuer or self.entity}</a:Issuer>
<p:Status><p:StatusCode Value="urn:oasis:names:tc:SAML:2.0:status:Success"/></p:Status>
<a:Assertion ID="_a1" Version="2.0" IssueInstant="{begins}">
<a:Issuer>{issuer or self.entity}</a:Issuer>
<a:Subject><a:NameID>{name_id or name}</a:NameID>
<a:SubjectConfirmation Method="urn:oasis:names:tc:SAML:2.0:cm:bearer">
<a:SubjectConfirmationData InResponseTo="{answers}" Recipient="{recipient}" NotOnOrAfter="{over}"/>
</a:SubjectConfirmation></a:Subject>
<a:Conditions NotBefore="{begins}" NotOnOrAfter="{over}"><a:AudienceRestriction>
<a:Audience>{audience}</a:Audience></a:AudienceRestriction></a:Conditions>
<a:AttributeStatement><a:Attribute Name="groups">{values}</a:Attribute>
<a:Attribute Name="mail"><a:AttributeValue>{name}@example.com</a:AttributeValue></a:Attribute>
</a:AttributeStatement></a:Assertion></p:Response>"""
        )
        if sign:
            element = root if sign == "Response" else root.find("a:Assertion", ns)
            signed = XMLSigner(
                method=methods.enveloped,
                c14n_algorithm="http://www.w3.org/2001/10/xml-exc-c14n#",
            ).sign(element, key=key or self.key, reference_uri="#" + element.get("ID"),
                   id_attribute="ID")  # fmt: skip
            if element is root:
                root = signed
            else:
                root.replace(element, signed)
        if change:
            change(root)
        return {
            "SAMLResponse": base64.b64encode(etree.tostring(root)).decode(),
            "RelayState": relay,
        }

    def metadata(self) -> str:
        pem = "".join(self.certificate().split("\n")[1:-2])
        return f"""<EntityDescriptor xmlns="urn:oasis:names:tc:SAML:2.0:metadata"
 entityID="{self.entity}"><IDPSSODescriptor><KeyDescriptor use="signing">
<KeyInfo xmlns="http://www.w3.org/2000/09/xmldsig#"><X509Data><X509Certificate>{pem}
</X509Certificate></X509Data></KeyInfo></KeyDescriptor>
<SingleSignOnService Binding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST"
 Location="https://idp.example/post"/>
<SingleSignOnService Binding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect"
 Location="{self.sign_in}"/></IDPSSODescriptor></EntityDescriptor>"""
