"""Discovery: find systems and accounts PAMX does not manage yet, and bring them in.

A source is a set of address ranges, or a stored account PAMX logs in with to list the
accounts of that account's own system (for a domain controller: the domain's accounts and
computers). The scheduler runs a source when it is due; "scan now" makes it due.

Every scan and every import works with a person's rights, checked at that moment: a scan
with those of whoever saved the source last, a rule's import with those of whoever saved the
rule last, and an import by hand with those of the person asking.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta
from fnmatch import fnmatchcase
from typing import Any

import structlog

from src.contracts.dto.discovery.discovery_dto import (
    FindingDTO,
    FindingFilterDTO,
    FoundDTO,
    RuleDTO,
    SourceDTO,
)
from src.contracts.dto.rotation.rotation_dto import RotationTargetDTO
from src.core.context import SYSTEM_ACTOR, Actor
from src.core.enums import Platform, Protocol, SafePermission
from src.core.permissions import INVENTORY_MANAGE
from src.errors.exceptions import AppError, ConflictError, NotFoundError
from src.models.base import utcnow
from src.repositories.discovery.discovery_repository import DiscoveryRepository
from src.repositories.rotation.rotation_account_repository import RotationAccountRepository
from src.rotation.drivers.base import Capability, DriverError, Outcome
from src.rotation.drivers.registry import DriverRegistry
from src.services.audit.audit_service import AuditService
from src.services.discovery import discovery_scan
from src.services.inventory.account_fields import ACCOUNT_FIELDS
from src.services.inventory.account_service import ACCOUNT_SECRET, AccountService
from src.services.inventory.target_service import TargetService
from src.services.rotation.rotation_store import ENABLE_FIELD
from src.services.safes.safe_access_service import SafeAccessService
from src.services.vault.vault_service import VaultService
from src.transport import network_scan
from src.transport.sites import SiteOffline

logger = structlog.get_logger(__name__)

# Longer than any scan may take: started earlier than this, its process is gone.
STALE = timedelta(minutes=30)


class InvalidSource(AppError):
    status_code = 422
    code = "invalid_source"


class ScanFailed(Exception):
    """A scan that found nothing out; the message is user-facing."""

    def __init__(self, message: str, *, retry: bool = True) -> None:
        super().__init__(message)
        # False: not again by itself, only when someone asks.
        self.retry = retry


def bare(username: str, platform: str) -> str:
    """An account name to compare: a domain writes one account several ways."""
    if platform == Platform.ACTIVE_DIRECTORY:
        username = username.rsplit("\\", 1)[-1].split("@")[0].lower()
    return username


def matches(rule: RuleDTO, finding: FindingDTO) -> bool:
    subject = finding.username if finding.kind == "account" else finding.address
    return (
        rule.enabled
        and rule.kind == finding.kind
        and rule.platform in (None, finding.platform)
        and (finding.privileged or not rule.privileged_only)
        and fnmatchcase(subject.lower(), rule.pattern.lower())
    )


class DiscoveryService:
    def __init__(
        self,
        repo: DiscoveryRepository,
        rotation_accounts: RotationAccountRepository,
        targets: TargetService,
        accounts: AccountService,
        access: SafeAccessService,
        vault: VaultService,
        audit: AuditService,
        registry: DriverRegistry,
        actor_for: Callable[[uuid.UUID], Awaitable[Actor | None]],
        *,
        connect_timeout: float,
        command_timeout: float,
    ) -> None:
        self._repo = repo
        self._rotation_accounts = rotation_accounts
        self._targets = targets
        self._accounts = accounts
        self._access = access
        self._vault = vault
        self._audit = audit
        self._registry = registry
        self._actor_for = actor_for
        self._timeouts = {"connect_timeout": connect_timeout, "command_timeout": command_timeout}

    # ── Sources ──

    async def sources(self) -> list[SourceDTO]:
        return await self._repo.sources()

    async def save_source(
        self, actor: Actor, source_id: uuid.UUID | None, values: dict[str, Any]
    ) -> SourceDTO:
        current = await self._source(source_id) if source_id else None
        if values["kind"] == "network":
            try:
                network_scan.addresses(values["cidrs"])
            except network_scan.RangeRefused as exc:
                raise InvalidSource(str(exc)) from exc
            values["cidrs"] = list(dict.fromkeys(c.strip() for c in values["cidrs"]))
            values["ports"] = sorted(set(values["ports"]))
            if not values["cidrs"] or not values["ports"]:
                raise InvalidSource("Give the address ranges and ports to look at")
            values["account_id"] = None
            await self._targets.require_site(values["site_id"])
        else:
            if values["account_id"] is None:
                raise InvalidSource("Choose the credential PAMX logs in with")
            values["cidrs"], values["ports"], values["site_id"] = [], [], None
            why = await self._login_refusal(actor, values["account_id"])
            if why:
                raise InvalidSource(why)
        scheduled = values["enabled"] and values["interval_hours"]
        values["due_at"] = (current and current.due_at or utcnow()) if scheduled else None
        saved = await self._repo.save_source(source_id, {**values, "owner_id": actor.id})
        source = await self._source(saved)
        await self._record(
            actor,
            "discovery.source_update" if source_id else "discovery.source_create",
            source,
            kind=source.kind,
            cidrs=source.cidrs,
            ports=source.ports,
            account=source.account_label,
            interval_hours=source.interval_hours,
            enabled=source.enabled,
        )
        return source

    async def delete_source(self, actor: Actor, source_id: uuid.UUID) -> None:
        source = await self._source(source_id)
        await self._repo.delete_source(source_id)
        await self._record(actor, "discovery.source_delete", source)

    async def scan_now(self, actor: Actor, source_id: uuid.UUID) -> SourceDTO:
        source = await self._source(source_id)
        if source.started_at and source.started_at > utcnow() - STALE:
            raise ConflictError("This source is being scanned right now")
        await self._repo.save_source(source_id, {"due_at": utcnow()})
        await self._record(actor, "discovery.scan_request", source)
        return await self._source(source_id)

    async def _source(self, source_id: uuid.UUID) -> SourceDTO:
        source = await self._repo.source(source_id)
        if source is None:
            raise NotFoundError("Source not found")
        return source

    async def _record(self, actor: Actor, action: str, what: Any, /, **details: Any) -> None:
        await self._audit.record(
            actor,
            action,
            object_type="discovery",
            object_id=what.id,
            details={"name": what.name, **details},
        )
        await self._repo.commit()

    async def _login_refusal(self, actor: Actor, account_id: uuid.UUID) -> str | None:
        """Why this person may not have PAMX log in with this account, or why it could not."""
        try:
            account = await self._accounts.get(account_id)
            await self._access.require(actor, account.safe.id, SafePermission.MANAGE_ACCOUNTS)
        except AppError as exc:
            return f"{exc.message} (the login credential)"
        target = await self._rotation_accounts.target_of(account_id)
        usable = {"password", "api_key"} if target.protocol == Protocol.API else {"password"}
        if target.platform == Platform.LINUX:
            usable.add("ssh_key")
        if account.secret_type not in usable or not account.secret_version:
            return f"{account.username} has no stored secret PAMX can log in with"
        return discovery_scan.scan_refusal(target, self._registry)

    # ── Scanning (the scheduler) ──

    async def due(self) -> list[uuid.UUID]:
        return await self._repo.due(utcnow(), STALE)

    async def run(self, source_id: uuid.UUID) -> bool:
        """Run a source that is due; False when another node took it first."""
        started = utcnow()
        claimed = await self._repo.claim(source_id, started, STALE)
        await self._repo.commit()
        if not claimed:
            return False
        source = await self._source(source_id)
        ok, retry, details = True, True, {}
        try:
            found = await self._scan(source)
            new = await self._store(source, found)
            ignored, imported, problems = await self._apply_rules(source)
            details = {"found": len(found), "new": new, "imported": imported, "ignored": ignored}
            summary = f"{len(found)} found, {new} for the first time"
            summary += f", {imported} imported and {ignored} ignored by rules" if new else ""
            if problems:
                details["problems"] = problems[:20]
                summary += f". {len(problems)} could not be imported: {problems[0]}"
        except ScanFailed as exc:
            ok, retry, summary = False, exc.retry, str(exc)
        except Exception as exc:
            logger.exception("discovery_failed", source=source.name)
            ok, summary = False, f"The scan stopped unexpectedly ({type(exc).__name__})"
            await self._repo.rollback()
        source = await self._repo.source(source_id)
        if source is None:  # deleted meanwhile
            return True
        changes: dict[str, Any] = {
            "started_at": None,
            "last_run_at": started,
            "last_ok": ok,
            "last_detail": summary,
        }
        if source.due_at is None and source.enabled and source.interval_hours and retry:
            changes["due_at"] = started + timedelta(hours=source.interval_hours)
        await self._repo.save_source(source_id, changes)
        await self._audit.record(
            SYSTEM_ACTOR,
            "discovery.scan",
            object_type="discovery",
            object_id=source_id,
            outcome="success" if ok else "failure",
            details={"name": source.name, "result": summary, **details},
        )
        await self._repo.commit()
        return True

    async def _scan(self, source: SourceDTO) -> list[FoundDTO]:
        owner = await self._actor_for(source.owner_id)
        if owner is None or not owner.can(INVENTORY_MANAGE):
            raise ScanFailed(
                f"{source.owner_name}, who saved this source, may no longer run it. "
                "Someone who may has to save it again.",
                retry=False,
            )
        if source.kind == "network":
            hosts = network_scan.addresses(source.cidrs)
            await self._repo.rollback()  # no transaction stays open while scanning
            try:
                return await network_scan.scan(hosts, source.ports, source.site_id)
            except SiteOffline as exc:
                raise ScanFailed(f"The remote network could not be reached: {exc}") from exc

        why = await self._login_refusal(owner, source.account_id)
        if why:
            raise ScanFailed(why)
        account = await self._accounts.get(source.account_id)
        target = await self._rotation_accounts.target_of(source.account_id)
        secret = await self._vault.read(
            owner_type=ACCOUNT_SECRET, owner_id=account.id, version=account.secret_version
        )
        enable = await self._enable_secret(source.account_id, target)
        await self._repo.rollback()
        try:
            return await discovery_scan.list_accounts(
                target, account.username, secret, enable, self._registry, **self._timeouts
            )
        except DriverError as exc:
            # A wrong password tried again every few hours would lock the account.
            refused = exc.result.outcome == Outcome.AUTH_FAILED
            more = ". Not tried again until someone scans by hand" if refused else ""
            raise ScanFailed(f"{exc.result.detail}{more}", retry=not refused) from exc

    async def _enable_secret(self, account_id: uuid.UUID, target: RotationTargetDTO) -> str | None:
        if Capability.ENABLE not in self._registry.for_target(target).capabilities:
            return None
        account = await self._rotation_accounts.get(account_id)
        if not account.fields_version:
            return None
        sealed = await self._vault.read(
            owner_type=ACCOUNT_FIELDS, owner_id=account_id, version=account.fields_version
        )
        return json.loads(sealed).get(ENABLE_FIELD) or None

    async def _store(self, source: SourceDTO, found: list[FoundDTO]) -> int:
        here, known, site_id = None, set(), source.site_id
        if source.account_id:
            here = await self._rotation_accounts.target_of(source.account_id)
            names = await self._repo.known_accounts(here.id)
            known = {bare(n, here.platform) for n in names}
            site_id = here.site_id
        targets = await self._repo.known_targets(site_id)
        rows: dict[tuple[str, int, str], tuple[FoundDTO, bool, uuid.UUID | None]] = {}
        for item in found:
            if item.username:
                row = (item, bare(item.username, item.platform) in known, here.id)
            else:
                target_id = targets.get((item.address.lower(), item.port))
                row = (item, target_id is not None, target_id)
            rows[(item.address, item.port, item.username)] = row
        new = await self._repo.record(source.id, list(rows.values()))
        await self._repo.commit()
        return new

    async def _apply_rules(self, source: SourceDTO) -> tuple[int, int, list[str]]:
        """The first rule that matches a new finding decides. (ignored, imported, problems)"""
        rules = await self._repo.rules()
        ignored = imported = 0
        problems: list[str] = []
        owners: dict[uuid.UUID, Actor | None] = {}
        for finding in await self._repo.new_findings(source.id):
            rule = next((r for r in rules if matches(r, finding)), None)
            if rule is None:
                continue
            if rule.action == "ignore":
                ignored += await self._repo.set_status([finding.id], "ignored")
                await self._repo.commit()
                continue
            if rule.owner_id not in owners:
                owners[rule.owner_id] = await self._actor_for(rule.owner_id)
            owner = owners[rule.owner_id]
            if owner is None or not owner.can(INVENTORY_MANAGE):
                why = f"{rule.owner_name}, who saved the rule {rule.name}, may no longer import"
            else:
                why = await self._import(owner, finding, rule.safe_id, rule=rule.name)
            if why:
                problems.append(why)
            else:
                imported += 1
        return ignored, imported, problems

    # ── Findings ──

    async def findings(
        self, filters: FindingFilterDTO, *, page: int, page_size: int
    ) -> tuple[list[FindingDTO], int]:
        return await self._repo.findings(filters, page=page, page_size=page_size)

    async def import_findings(
        self, actor: Actor, ids: list[uuid.UUID], safe_id: uuid.UUID | None
    ) -> tuple[int, list[str]]:
        found = await self._repo.findings_by_id(ids)
        if safe_id is None and any(f.kind == "account" for f in found):
            raise InvalidSource("Choose the folder the credentials go into")
        problems = [
            why for f in found if (why := await self._import(actor, f, safe_id)) is not None
        ]
        return len(found) - len(problems), problems

    async def set_status(self, actor: Actor, ids: list[uuid.UUID], status: str) -> int:
        changed = await self._repo.set_status(ids, status)
        await self._audit.record(
            actor,
            "discovery.ignore" if status == "ignored" else "discovery.restore",
            object_type="discovery",
            details={"count": changed},
        )
        await self._repo.commit()
        return changed

    async def _import(
        self, actor: Actor, finding: FindingDTO, safe_id: uuid.UUID | None, rule: str | None = None
    ) -> str | None:
        """Bring one finding into PAMX; the reason when that is not possible."""
        what = finding.address
        if finding.username:
            what = f"{finding.username} on {finding.target_name or finding.address}"
        if finding.status == "imported":
            return f"{what}: already in PAMX"
        origin = {"description": f"Found by discovery ({finding.source_name})"}
        try:
            if finding.kind == "account":
                target_id = finding.target_id
                account = await self._accounts.create(
                    actor,
                    {
                        "target_id": target_id,
                        "safe_id": safe_id,
                        "username": finding.username,
                        **origin,
                    },
                    None,
                )
                await self._link_login(actor, account.id, finding)
            else:
                target_id = (
                    await self._targets.create(actor, {**await self._new_target(finding), **origin})
                ).id
        except AppError as exc:
            await self._repo.rollback()
            return f"{what}: {exc.message}"
        await self._repo.set_status([finding.id], "imported", target_id)
        await self._audit.record(
            actor,
            "discovery.import",
            object_type="discovery",
            object_id=finding.id,
            details={"what": what, "source": finding.source_name, "rule": rule},
        )
        await self._repo.commit()
        return None

    async def _link_login(self, actor: Actor, account_id: uuid.UUID, finding: FindingDTO) -> None:
        """Let the source's login set the new account's password, which PAMX does not know:
        "Reconcile" then takes the account over. Left out where that is not allowed."""
        login = finding.source_account_id
        try:
            if login is None or login == account_id:
                return
            await self._accounts.authorise(
                actor, await self._accounts.get(login), SafePermission.MANAGE_ACCOUNTS
            )
            await self._accounts.update(actor, account_id, {"reconcile_account_id": login})
        except AppError:
            await self._repo.rollback()

    async def _new_target(self, finding: FindingDTO) -> dict[str, Any]:
        name = finding.address
        if await self._targets.find_by_name(name):
            name = f"{finding.address}:{finding.port}"
        return {
            "name": name,
            "address": finding.address,
            "port": finding.port,
            "platform": finding.platform,
            "protocol": finding.protocol,
            "site_id": await self._site_of(finding),
        }

    async def _site_of(self, finding: FindingDTO) -> uuid.UUID | None:
        """The network it was seen on: the scan's, or that of the system that knew of it."""
        if finding.source_account_id:
            return (await self._rotation_accounts.target_of(finding.source_account_id)).site_id
        return (await self._source(finding.source_id)).site_id

    # ── Rules ──

    async def rules(self) -> list[RuleDTO]:
        return await self._repo.rules()

    async def save_rule(
        self, actor: Actor, rule_id: uuid.UUID | None, values: dict[str, Any]
    ) -> RuleDTO:
        if rule_id:
            await self._rule(rule_id)
        if values["safe_id"]:
            await self._access.require(
                actor, values["safe_id"], SafePermission.MANAGE_ACCOUNTS, what="Folder"
            )
        saved = await self._repo.save_rule(rule_id, {**values, "owner_id": actor.id})
        rule = await self._rule(saved)
        await self._record(
            actor,
            "discovery.rule_update" if rule_id else "discovery.rule_create",
            rule,
            **{
                k: str(v) if isinstance(v, uuid.UUID) else v
                for k, v in values.items()
                if k != "name"
            },
        )
        return rule

    async def delete_rule(self, actor: Actor, rule_id: uuid.UUID) -> None:
        rule = await self._rule(rule_id)
        await self._repo.delete_rule(rule_id)
        await self._record(actor, "discovery.rule_delete", rule)

    async def _rule(self, rule_id: uuid.UUID) -> RuleDTO:
        rule = await self._repo.rule(rule_id)
        if rule is None:
            raise NotFoundError("Rule not found")
        return rule
