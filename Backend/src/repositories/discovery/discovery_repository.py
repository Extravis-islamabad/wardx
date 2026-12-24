"""Discovery sources, findings and rules (schema discovery)."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.discovery.discovery_dto import (
    FindingDTO,
    FindingFilterDTO,
    FoundDTO,
    RuleDTO,
    SourceDTO,
)
from src.errors.exceptions import ConflictError
from src.models import Account, DiscoveryFinding, DiscoveryRule, DiscoverySource, Safe, Target
from src.repositories.base import BaseRepository
from src.repositories.identity.user_names import display_names

_ROWS_PER_INSERT = 500


def _finding(row: DiscoveryFinding, source: DiscoverySource, target_name: str | None) -> FindingDTO:
    return FindingDTO(
        id=row.id,
        source_id=row.source_id,
        source_name=source.name,
        source_account_id=source.account_id,
        kind=row.kind,
        address=row.address,
        port=row.port,
        platform=row.platform,
        protocol=row.protocol,
        username=row.username,
        privileged=row.privileged,
        detail=row.detail,
        target_id=row.target_id,
        target_name=target_name,
        status=row.status,
        first_seen_at=row.first_seen_at,
        last_seen_at=row.last_seen_at,
        gone=bool(source.last_ok and source.last_run_at and row.last_seen_at < source.last_run_at),
    )


class DiscoveryRepository(BaseRepository):
    # ── Sources ──

    async def _sources(self, *conditions) -> list[SourceDTO]:
        new = (
            select(func.count())
            .where(
                DiscoveryFinding.source_id == DiscoverySource.id, DiscoveryFinding.status == "new"
            )
            .scalar_subquery()
        )
        rows = (
            await self._session.execute(
                select(DiscoverySource, Account.username, Target.name, new)
                .outerjoin(Account, Account.id == DiscoverySource.account_id)
                .outerjoin(Target, Target.id == Account.target_id)
                .where(*conditions)
                .order_by(func.lower(DiscoverySource.name))
                .execution_options(populate_existing=True)
            )
        ).all()
        names = await display_names(self._session, {str(row.owner_id) for row, *_ in rows})
        return [
            SourceDTO(
                id=row.id,
                name=row.name,
                kind=row.kind,
                cidrs=list(row.cidrs),
                ports=list(row.ports),
                account_id=row.account_id,
                account_label=f"{username} on {target}" if username else None,
                interval_hours=row.interval_hours,
                enabled=row.enabled,
                owner_id=row.owner_id,
                owner_name=names.get(str(row.owner_id), ""),
                due_at=row.due_at,
                started_at=row.started_at,
                last_run_at=row.last_run_at,
                last_ok=row.last_ok,
                last_detail=row.last_detail,
                new_count=count,
                site_id=row.site_id,
            )
            for row, username, target, count in rows
        ]

    async def sources(self) -> list[SourceDTO]:
        return await self._sources()

    async def source(self, source_id: uuid.UUID) -> SourceDTO | None:
        found = await self._sources(DiscoverySource.id == source_id)
        return found[0] if found else None

    async def save_source(self, source_id: uuid.UUID | None, values: dict[str, Any]) -> uuid.UUID:
        return await self._save(DiscoverySource, source_id, values, "A source")

    async def delete_source(self, source_id: uuid.UUID) -> None:
        await self._session.execute(delete(DiscoverySource).where(DiscoverySource.id == source_id))

    async def due(self, now: datetime, stale: timedelta) -> list[uuid.UUID]:
        """Sources to run now. One started longer ago than ``stale`` died with its process."""
        return list(
            await self._session.scalars(
                select(DiscoverySource.id)
                .where(DiscoverySource.due_at <= now, self._idle(now, stale))
                .order_by(DiscoverySource.due_at)
                .limit(20)
            )
        )

    async def claim(self, source_id: uuid.UUID, now: datetime, stale: timedelta) -> bool:
        result = await self._session.execute(
            update(DiscoverySource)
            .where(
                DiscoverySource.id == source_id,
                DiscoverySource.due_at <= now,
                self._idle(now, stale),
            )
            .values(started_at=now, due_at=None)
        )
        return result.rowcount == 1

    @staticmethod
    def _idle(now: datetime, stale: timedelta):
        return or_(DiscoverySource.started_at.is_(None), DiscoverySource.started_at < now - stale)

    # ── Findings ──

    async def known_accounts(self, target_id: uuid.UUID) -> list[str]:
        return list(
            await self._session.scalars(
                select(Account.username).where(Account.target_id == target_id)
            )
        )

    async def known_targets(self, site_id: uuid.UUID | None) -> dict[tuple[str, int], uuid.UUID]:
        """Those on one network: the same address elsewhere is another system."""
        rows = await self._session.execute(
            select(func.lower(Target.address), Target.port, Target.id).where(
                Target.owner_id.is_(None), Target.site_id.is_not_distinct_from(site_id)
            )
        )
        return {(address, port): target_id for address, port, target_id in rows}

    async def record(
        self, source_id: uuid.UUID, found: Sequence[tuple[FoundDTO, bool, uuid.UUID | None]]
    ) -> int:
        """Store what a scan saw: (it, already in PAMX, its target). How many are news."""
        before = await self._session.scalar(
            select(func.count()).where(DiscoveryFinding.source_id == source_id)
        )
        rows = [
            {
                "id": uuid.uuid4(),
                "source_id": source_id,
                "kind": "account" if f.username else "target",
                "address": f.address,
                "port": f.port,
                "platform": str(f.platform),
                "protocol": str(f.protocol),
                "username": f.username,
                "privileged": f.privileged,
                "detail": f.detail,
                "target_id": target_id,
                "status": "imported" if known else "new",
            }
            for f, known, target_id in found
        ]
        for at in range(0, len(rows), _ROWS_PER_INSERT):
            stmt = insert(DiscoveryFinding).values(rows[at : at + _ROWS_PER_INSERT])
            new = stmt.excluded
            await self._session.execute(
                stmt.on_conflict_do_update(
                    constraint="uq_discovery_finding",
                    set_={
                        "platform": new.platform,
                        "protocol": new.protocol,
                        "privileged": new.privileged,
                        "detail": new.detail,
                        "target_id": new.target_id,
                        "last_seen_at": func.now(),
                        # Ignored stays ignored; what was removed from PAMX is new again.
                        "status": case(
                            (new.status == "imported", "imported"),
                            (DiscoveryFinding.status == "ignored", "ignored"),
                            else_="new",
                        ),
                    },
                )
            )
        after = await self._session.scalar(
            select(func.count()).where(DiscoveryFinding.source_id == source_id)
        )
        return after - before

    def _find(self, *conditions):
        return (
            select(DiscoveryFinding, DiscoverySource, Target.name)
            .join(DiscoverySource, DiscoverySource.id == DiscoveryFinding.source_id)
            .outerjoin(Target, Target.id == DiscoveryFinding.target_id)
            .where(*conditions)
            .execution_options(populate_existing=True)
        )

    async def findings(
        self, filters: FindingFilterDTO, *, page: int, page_size: int
    ) -> tuple[list[FindingDTO], int]:
        conditions = []
        if filters.status:
            conditions.append(DiscoveryFinding.status == filters.status)
        if filters.kind:
            conditions.append(DiscoveryFinding.kind == filters.kind)
        if filters.source_id:
            conditions.append(DiscoveryFinding.source_id == filters.source_id)
        if filters.search:
            word = filters.search.lower()
            conditions.append(
                or_(
                    func.lower(DiscoveryFinding.address).contains(word, autoescape=True),
                    func.lower(DiscoveryFinding.username).contains(word, autoescape=True),
                )
            )
        total = await self._session.scalar(
            select(func.count()).select_from(DiscoveryFinding).where(*conditions)
        )
        rows = await self._session.execute(
            self._find(*conditions)
            .order_by(
                DiscoveryFinding.privileged.desc(),
                DiscoveryFinding.address,
                DiscoveryFinding.port,
                func.lower(DiscoveryFinding.username),
                DiscoveryFinding.id,
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return [_finding(*row) for row in rows], total or 0

    async def findings_by_id(self, ids: Iterable[uuid.UUID]) -> list[FindingDTO]:
        rows = await self._session.execute(self._find(DiscoveryFinding.id.in_(list(ids))))
        return [_finding(*row) for row in rows]

    async def new_findings(self, source_id: uuid.UUID) -> list[FindingDTO]:
        rows = await self._session.execute(
            self._find(DiscoveryFinding.source_id == source_id, DiscoveryFinding.status == "new")
        )
        return [_finding(*row) for row in rows]

    async def set_status(
        self, ids: Iterable[uuid.UUID], status: str, target_id: uuid.UUID | None = None
    ) -> int:
        """Imported things keep their status unless ``status`` is 'imported' itself."""
        values: dict[str, Any] = {"status": status}
        if target_id is not None:
            values["target_id"] = target_id
        result = await self._session.execute(
            update(DiscoveryFinding)
            .where(DiscoveryFinding.id.in_(list(ids)), DiscoveryFinding.status != "imported")
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount

    # ── Rules ──

    async def rules(self, *conditions) -> list[RuleDTO]:
        rows = (
            await self._session.execute(
                select(DiscoveryRule, Safe.name)
                .outerjoin(Safe, Safe.id == DiscoveryRule.safe_id)
                .where(*conditions)
                .order_by(DiscoveryRule.position, func.lower(DiscoveryRule.name))
                .execution_options(populate_existing=True)
            )
        ).all()
        names = await display_names(self._session, {str(row.owner_id) for row, _ in rows})
        return [
            RuleDTO(
                id=row.id,
                name=row.name,
                position=row.position,
                enabled=row.enabled,
                kind=row.kind,
                platform=row.platform,
                pattern=row.pattern,
                privileged_only=row.privileged_only,
                action=row.action,
                safe_id=row.safe_id,
                safe_name=safe_name,
                owner_id=row.owner_id,
                owner_name=names.get(str(row.owner_id), ""),
            )
            for row, safe_name in rows
        ]

    async def rule(self, rule_id: uuid.UUID) -> RuleDTO | None:
        found = await self.rules(DiscoveryRule.id == rule_id)
        return found[0] if found else None

    async def save_rule(self, rule_id: uuid.UUID | None, values: dict[str, Any]) -> uuid.UUID:
        return await self._save(DiscoveryRule, rule_id, values, "A rule")

    async def delete_rule(self, rule_id: uuid.UUID) -> None:
        await self._session.execute(delete(DiscoveryRule).where(DiscoveryRule.id == rule_id))

    async def _save(
        self, model, row_id: uuid.UUID | None, values: dict[str, Any], what: str
    ) -> uuid.UUID:
        row = await self._session.get(model, row_id) if row_id else model()
        for field, value in values.items():
            setattr(row, field, value)
        self._session.add(row)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            raise ConflictError(f"{what} with this name already exists") from exc
        return row.id
