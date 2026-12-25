"""One message to a browser's push service (RFC 8030, 8291 and 8292).

The service (Google, Apple, Mozilla or Microsoft) passes it on to the device without being able
to read it: it is encrypted for the device alone. PAMX signs with a key the browser was given
when the person turned notifications on.
"""

from __future__ import annotations

import base64
import binascii
import os
import time

import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from src.transport import webhook

# Nobody else gets a request: the address comes from the person's browser.
SERVICES = (
    "fcm.googleapis.com",
    ".push.apple.com",
    ".push.services.mozilla.com",
    ".notify.windows.com",
)
_CURVE = ec.SECP256R1()
_KEEP = 24 * 3600  # how long the service tries to reach a device that is off
_SIGNED_FOR = 12 * 3600
_RECORD = 4096
_LONGEST = 3000  # bytes; services take 4096 with everything around it


class PushError(Exception):
    """It may work later."""


class NotAccepted(PushError):
    """The service will not take this message, now or later."""


class DeviceGone(PushError):
    """Notifications are off on the device, or it is no more."""


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _point(key: ec.EllipticCurvePublicKey) -> bytes:
    return key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )


def new_key() -> tuple[str, str]:
    """(private key as PEM, public key as browsers want it)."""
    key = ec.generate_private_key(_CURVE)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return pem.decode(), b64(_point(key.public_key()))


def known_service(endpoint: str) -> bool:
    try:
        parts = webhook.parse(endpoint)
    except webhook.WebhookError:
        return False
    host = parts.hostname or ""
    return parts.port in (None, 443) and any(
        host.endswith(s) if s.startswith(".") else host == s for s in SERVICES
    )


def usable_keys(p256dh: str, auth: str) -> bool:
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(_CURVE, unb64(p256dh))
        return len(unb64(auth)) == 16
    except (ValueError, binascii.Error):
        return False


def _derive(secret: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    return HKDF(hashes.SHA256(), length, salt, info).derive(secret)


def encrypt(
    text: bytes,
    p256dh: str,
    auth: str,
    ours: ec.EllipticCurvePrivateKey | None = None,
    salt: bytes | None = None,
) -> bytes:
    """``ours`` and ``salt`` are new for every message; given only to check the known example."""
    ours, salt = ours or ec.generate_private_key(_CURVE), salt or os.urandom(16)
    device = unb64(p256dh)
    point = _point(ours.public_key())
    shared = ours.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(_CURVE, device))
    secret = _derive(shared, unb64(auth), b"WebPush: info\0" + device + point, 32)
    key = _derive(secret, salt, b"Content-Encoding: aes128gcm\0", 16)
    nonce = _derive(secret, salt, b"Content-Encoding: nonce\0", 12)
    head = salt + _RECORD.to_bytes(4, "big") + len(point).to_bytes(1, "big") + point
    return head + AESGCM(key).encrypt(nonce, text[:_LONGEST] + b"\x02", None)


async def send(
    endpoint: str, p256dh: str, auth: str, text: bytes, *, key_pem: str, contact: str, urgent: bool
) -> None:
    parts = webhook.parse(endpoint)
    public = serialization.load_pem_private_key(key_pem.encode(), None).public_key()
    signed = jwt.encode(
        {
            "aud": f"https://{parts.netloc}",
            "exp": int(time.time()) + _SIGNED_FOR,
            "sub": contact,
        },
        key_pem,
        algorithm="ES256",
    )
    headers = {
        "Authorization": f"vapid t={signed}, k={b64(_point(public))}",
        "Content-Type": "application/octet-stream",
        "Content-Encoding": "aes128gcm",
        "TTL": str(_KEEP),
        "Urgency": "high" if urgent else "normal",
    }
    try:
        status = await webhook.call(endpoint, encrypt(text, p256dh, auth), headers)
    except webhook.WebhookError as exc:
        raise PushError(str(exc)) from exc
    if status in (404, 410):
        raise DeviceGone("Notifications are off on this device")
    if status == 429 or status >= 500:
        raise PushError(f"{parts.hostname} answered {status}")
    if not 200 <= status < 300:
        raise NotAccepted(f"{parts.hostname} refused the message ({status})")
