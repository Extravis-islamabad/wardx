"""Notifications on people's own phones and computers.

What rings the bell in PAMX also appears on the devices where the person turned that on; the
notification in PAMX stays the original. What they have read there by then is not sent.
"""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from urllib.parse import urlsplit

import structlog

from src.contracts.dto.notify.mail_dto import TO_DECIDE, topic_of
from src.contracts.dto.notify.push_dto import DuePushDTO, PushDeviceDTO
from src.core.context import Actor
from src.errors.exceptions import AppError, NotFoundError
from src.models.base import utcnow
from src.repositories.notify.push_repository import PushRepository
from src.services.audit.audit_service import AuditService
from src.services.vault.vault_service import VaultService
from src.transport import push

logger = structlog.get_logger(__name__)

SECRET = "push_key"
_MOST_DEVICES = 10
_HOLD = timedelta(minutes=5)
_TOO_OLD = timedelta(days=1)
_LONGEST_WAIT = 60  # minutes
_LONGEST_TEXT = 300


class InvalidDevice(AppError):
    status_code = 422
    code = "invalid_push_device"


class PushFailed(AppError):
    status_code = 502
    code = "push_failed"


def message(due: DuePushDTO) -> bytes:
    shown = {
        "id": str(due.id),
        "title": due.title[:_LONGEST_TEXT],
        "body": (due.body or "")[:_LONGEST_TEXT],
        "about": due.object_type or "",
    }
    return json.dumps(shown, ensure_ascii=False).encode()


class PushService:
    def __init__(self, repo: PushRepository, vault: VaultService, audit: AuditService) -> None:
        self._repo = repo
        self._vault = vault
        self._audit = audit

    # ── Devices ──

    async def public_key(self) -> str:
        """What a browser needs to turn notifications on; made when first asked for."""
        found = await self._repo.key()
        if found:
            return found[1]
        key_id = uuid.uuid4()
        private, public = push.new_key()
        if await self._repo.add_key(key_id, public):
            await self._vault.store(
                owner_type=SECRET, owner_id=key_id, version=1, plaintext=private, created_by=None
            )
        await self._repo.commit()
        return (await self._repo.key())[1]

    async def mine(self, actor: Actor) -> list[PushDeviceDTO]:
        return await self._repo.devices(actor.id)

    async def add(
        self, actor: Actor, *, name: str, endpoint: str, p256dh: str, auth: str, console_url: str
    ) -> PushDeviceDTO:
        if not push.known_service(endpoint):
            raise InvalidDevice("This browser's push service is not one PAMX sends to")
        if not push.usable_keys(p256dh, auth):
            raise InvalidDevice("The browser's keys are not usable")
        parts = urlsplit(console_url)
        if parts.scheme != "https" or not parts.hostname:
            raise InvalidDevice("Notifications need PAMX at an address with https://")
        mine = await self._repo.devices(actor.id)
        if len(mine) >= _MOST_DEVICES and all(d.endpoint != endpoint for d in mine):
            raise InvalidDevice(f"You have {_MOST_DEVICES} devices. Remove one first")
        saved = await self._repo.save(
            actor.id,
            endpoint,
            {
                "name": name,
                "p256dh": p256dh,
                "auth": auth,
                "console_url": f"https://{parts.netloc}",
            },
        )
        await self._record(actor, "user.push_add", saved, name)
        return await self._own(actor, saved)

    async def remove(self, actor: Actor, device_id: uuid.UUID) -> None:
        device = await self._own(actor, device_id)
        await self._repo.remove(device.id)
        await self._record(actor, "user.push_remove", device.id, device.name)

    async def test(self, actor: Actor, device_id: uuid.UUID) -> None:
        device = await self._own(actor, device_id)
        shown = {
            "id": "test",
            "title": "This is a test",
            "body": "Notifications work.",
            "about": "",
        }
        key = await self._key()
        await self._repo.commit()
        try:
            await self._send(device, key, json.dumps(shown).encode(), urgent=True)
        except push.DeviceGone as exc:
            await self._repo.remove(device.id)
            await self._repo.commit()
            raise PushFailed(f"{exc}. Turn them on again there") from exc
        except push.PushError as exc:
            raise PushFailed(str(exc)) from exc
        await self._repo.went(device.id, None)
        await self._repo.commit()

    async def _own(self, actor: Actor, device_id: uuid.UUID) -> PushDeviceDTO:
        for device in await self._repo.devices(actor.id):
            if device.id == device_id:
                return device
        raise NotFoundError("Device not found")

    async def _record(self, actor: Actor, action: str, device_id: uuid.UUID, name: str) -> None:
        await self._audit.record(
            actor,
            action,
            object_type="user",
            object_id=actor.id,
            details={"device": name, "device_id": str(device_id)},
        )
        await self._repo.commit()

    # ── Sending (the scheduler) ──

    async def send_next(self) -> bool:
        """Send one notification to all devices of its person. False when nothing is due."""
        now = utcnow()
        due = await self._repo.take(now, _HOLD, now - _TOO_OLD)
        await self._repo.commit()
        if due is None:
            return False
        devices = await self._repo.devices(due.user_id) if due.wanted else []
        again = False
        if devices:
            key = await self._key()
            await self._repo.commit()  # no transaction stays open while the other side answers
            for device in devices:
                again |= await self._try(device, key, due)
        wait = timedelta(minutes=min(2**due.attempts, _LONGEST_WAIT))
        await self._repo.later(due.id, utcnow() + wait if again else None)
        await self._repo.commit()
        return True

    async def _try(self, device: PushDeviceDTO, key: str, due: DuePushDTO) -> bool:
        """Whether to try again. A device that shows it already replaces it without a sound."""
        problem, again = None, False
        try:
            await self._send(device, key, message(due), urgent=topic_of(due.kind) == TO_DECIDE)
        except push.DeviceGone:
            await self._repo.remove(device.id)
        except push.NotAccepted as exc:
            problem = str(exc)
        except push.PushError as exc:
            problem, again = str(exc), True
        except Exception as exc:
            logger.exception("push_failed")
            problem = f"It stopped unexpectedly ({type(exc).__name__})"
        await self._repo.went(device.id, problem)
        await self._repo.commit()
        return again

    async def _key(self) -> str:
        key_id, _ = await self._repo.key()
        return await self._vault.read(owner_type=SECRET, owner_id=key_id, version=1)

    @staticmethod
    async def _send(device: PushDeviceDTO, key: str, text: bytes, *, urgent: bool) -> None:
        await push.send(
            device.endpoint,
            device.p256dh,
            device.auth,
            text,
            key_pem=key,
            contact=device.console_url,
            urgent=urgent,
        )
