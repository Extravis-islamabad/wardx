"""A security key and the browser in front of it, in software."""

from __future__ import annotations

import hashlib
import json
import os
import struct

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fido2.cose import ES256
from fido2.utils import websafe_decode, websafe_encode
from fido2.webauthn import (
    Aaguid,
    AttestationObject,
    AttestedCredentialData,
    AuthenticatorData,
)


class FakeKey:
    def __init__(self) -> None:
        self.private = ec.generate_private_key(ec.SECP256R1())
        self.id = os.urandom(32)
        self.count = 0
        self.host = ""

    def _client(self, kind: str, options: dict, origin: str) -> bytes:
        said = {"type": f"webauthn.{kind}", "challenge": options["challenge"], "origin": origin}
        return json.dumps(said).encode()

    def _data(self, host: str, credential: bytes = b"") -> bytes:
        self.count += 1
        flags = 0x01 | (0x40 if credential else 0)
        head = hashlib.sha256(host.encode()).digest() + struct.pack(">BI", flags, self.count)
        return head + credential

    def make(self, options: dict, origin: str) -> dict:
        self.host = options["rp"]["id"]
        public = ES256.from_cryptography_key(self.private.public_key())
        credential = AttestedCredentialData.create(Aaguid(bytes(16)), self.id, public)
        data = AuthenticatorData(self._data(self.host, bytes(credential)))
        made = AttestationObject.create("none", data, {})
        return self._answer(
            clientDataJSON=self._client("create", options, origin), attestationObject=bytes(made)
        )

    def sign(self, options: dict, origin: str) -> dict:
        assert websafe_encode(self.id) in [c["id"] for c in options["allowCredentials"]]
        assert websafe_decode(options["challenge"])
        data, client = self._data(options["rpId"]), self._client("get", options, origin)
        signed = data + hashlib.sha256(client).digest()
        return self._answer(
            clientDataJSON=client,
            authenticatorData=data,
            signature=self.private.sign(signed, ec.ECDSA(hashes.SHA256())),
        )

    def _answer(self, **response: bytes) -> dict:
        return {
            "id": websafe_encode(self.id),
            "rawId": websafe_encode(self.id),
            "type": "public-key",
            "clientExtensionResults": {},
            "response": {k: websafe_encode(v) for k, v in response.items()},
        }
