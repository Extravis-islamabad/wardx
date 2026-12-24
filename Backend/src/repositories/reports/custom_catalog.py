"""What custom reports can look at: the datasets and their columns.

Only what is listed here can be asked for, so a report never reaches password hashes, sealed
secrets or personal folders, whatever its definition says.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Text, and_, case, cast, exists, extract, func, or_, select
from sqlalchemy.orm import aliased

from src.contracts.dto.reports.custom_report_dto import (
    LIST,
    NUMBER,
    TEXT,
    TIME,
    YES_NO,
    ColumnDTO,
    DatasetDTO,
)
from src.core.permissions import ACCESS_VIEW_ALL, SESSIONS_VIEW_ALL
from src.models import (
    AccessRequest,
    Account,
    Alert,
    AuditEvent,
    Checkout,
    CustomRole,
    GatewaySession,
    Safe,
    SafeMember,
    SessionCommand,
    Site,
    Target,
    User,
    UserMfa,
)


@dataclass(frozen=True)
class Column:
    label: str
    type: str
    # From the reader's time zone to the SQL expression.
    sql: Callable[[str], Any]
    choices: tuple[str, ...] = ()


@dataclass(frozen=True)
class Dataset:
    label: str
    hint: str
    # What it selects from, joins included.
    source: Any
    columns: dict[str, Column]
    conditions: tuple[Any, ...] = ()
    # On top of audit.view.
    permission: str | None = None
    # Newest first, unless the report says otherwise.
    order: Any = None

    def dto(self, key: str) -> DatasetDTO:
        found = [ColumnDTO(k, c.label, c.type, c.choices) for k, c in self.columns.items()]
        return DatasetDTO(key, self.label, self.hint, found)


def _col(label: str, type_: str, sql: Any, *choices: str) -> Column:
    return Column(label, type_, lambda _: sql, choices)


_INT = AuditEvent.seq.type


def _days(at: Any) -> Any:
    """Whole days since ``at``."""
    return cast(func.floor(extract("epoch", func.now() - at) / 86400), _INT)


def _by_time(at: Any) -> dict[str, Column]:
    """The time cut to its day or month, to count by."""

    def cut(pattern: str) -> Callable[[str], Any]:
        return lambda zone: func.to_char(func.timezone(zone, at), pattern)

    return {
        "day": Column("Day", TEXT, cut("YYYY-MM-DD")),
        "month": Column("Month", TEXT, cut("YYYY-MM")),
        "hour": Column("Hour of the day", TEXT, cut("HH24")),
    }


def _person(user: Any) -> Any:
    return func.coalesce(func.nullif(user.full_name, ""), user.username)


_ACCOUNT = {
    "account": _col("Credential", TEXT, Account.username),
    "target": _col("Asset", TEXT, Target.name),
    "platform": _col("Platform", TEXT, Target.platform),
    "folder": _col("Folder", TEXT, Safe.name),
}
_NOT_PERSONAL = Safe.owner_id.is_(None)


def _with_account(model: Any, user_id: Any) -> Any:
    return (
        model.__table__.join(User, User.id == user_id)
        .join(Account, Account.id == model.account_id)
        .join(Target, Target.id == Account.target_id)
        .join(Safe, Safe.id == Account.safe_id)
    )


_decider = aliased(User)
_origin = aliased(Safe)
_member = aliased(User)

_WHO = {
    "person": _col("Person", TEXT, _person(User)),
    "username": _col("User name", TEXT, User.username),
}
_SESSION_ENDS = func.coalesce(GatewaySession.ended_at, func.now())
_session_source = (
    GatewaySession.__table__.join(User, User.id == GatewaySession.user_id)
    .outerjoin(Account, Account.id == GatewaySession.account_id)
    .outerjoin(Safe, Safe.id == Account.safe_id)
)
_SESSION_WHERE = or_(Safe.id.is_(None), _NOT_PERSONAL)
_SESSION = {
    **_WHO,
    "account": _col("Credential", TEXT, GatewaySession.account_username),
    "target": _col("Asset", TEXT, GatewaySession.target_name),
    "address": _col("Address", TEXT, GatewaySession.target_address),
    "folder": _col("Folder", TEXT, Safe.name),
}

DATASETS: dict[str, Dataset] = {
    "events": Dataset(
        "Activity log",
        "Everything that happened, except page views.",
        AuditEvent.__table__.outerjoin(Safe, Safe.id == AuditEvent.safe_id),
        {
            "time": _col("Time", TIME, AuditEvent.occurred_at),
            **_by_time(AuditEvent.occurred_at),
            "person": _col("Person", TEXT, AuditEvent.actor_name),
            "action": _col("Action", TEXT, AuditEvent.action),
            "outcome": _col("Result", TEXT, AuditEvent.outcome, "success", "failure"),
            "object_type": _col("About", TEXT, AuditEvent.object_type),
            "folder": _col("Folder", TEXT, Safe.name),
            "source_ip": _col("From address", TEXT, AuditEvent.source_ip),
            "details": _col("Details", TEXT, cast(AuditEvent.details, Text)),
        },
        (AuditEvent.action.not_like("%.view"), or_(Safe.id.is_(None), _NOT_PERSONAL)),
        order=AuditEvent.seq.desc(),
    ),
    "accounts": Dataset(
        "Credentials",
        "Every credential and the state of its password.",
        Account.__table__.join(Target, Target.id == Account.target_id)
        .join(Safe, Safe.id == Account.safe_id)
        .outerjoin(Site, Site.id == Target.site_id),
        {
            **_ACCOUNT,
            "address": _col("Address", TEXT, Target.address),
            "protocol": _col("Protocol", TEXT, Target.protocol),
            "site": _col("Site", TEXT, Site.name),
            "type": _col("Secret type", TEXT, Account.secret_type),
            "description": _col("Description", TEXT, Account.description),
            "password_set": _col("Password set", TIME, Account.secret_updated_at),
            "password_age": _col("Password age (days)", NUMBER, _days(Account.secret_updated_at)),
            "last_changed": _col("Last change by PAMX", TIME, Account.last_rotated_at),
            "last_change": _col("Result of the last change", TEXT, Account.last_rotation_status),
            "last_verified": _col("Last checked", TIME, Account.last_verified_at),
            "verified": _col("Result of the last check", TEXT, Account.sync_status),
            "risks": _col("Risks", LIST, Account.risk_flags),
            "rotation_allowed": _col("Password changes allowed", YES_NO, Target.rotation_allowed),
            "created": _col("Added", TIME, Account.created_at),
        },
        (_NOT_PERSONAL,),
    ),
    "targets": Dataset(
        "Assets",
        "The systems credentials are on.",
        Target.__table__.outerjoin(Site, Site.id == Target.site_id),
        {
            "target": _col("Asset", TEXT, Target.name),
            "address": _col("Address", TEXT, Target.address),
            "platform": _col("Platform", TEXT, Target.platform),
            "protocol": _col("Protocol", TEXT, Target.protocol),
            "port": _col("Port", NUMBER, Target.port),
            "site": _col("Site", TEXT, Site.name),
            "tags": _col("Tags", LIST, Target.tags),
            "active": _col("Active", YES_NO, Target.is_active),
            "rotation_allowed": _col("Password changes allowed", YES_NO, Target.rotation_allowed),
            "accounts": _col(
                "Credentials",
                NUMBER,
                select(func.count(Account.id))
                .join(Safe, Safe.id == Account.safe_id)
                .where(Account.target_id == Target.id, _NOT_PERSONAL)
                .correlate(Target)
                .scalar_subquery(),
            ),
            "created": _col("Added", TIME, Target.created_at),
        },
        (Target.owner_id.is_(None),),
    ),
    "checkouts": Dataset(
        "Credentials used",
        "Who had which credential, from when to when.",
        _with_account(Checkout, Checkout.user_id),
        {
            **_WHO,
            **_ACCOUNT,
            "time": _col("Checked out", TIME, Checkout.checked_out_at),
            **_by_time(Checkout.checked_out_at),
            "until": _col("Allowed until", TIME, Checkout.expires_at),
            "returned": _col("Returned", TIME, Checkout.checked_in_at),
            "status": _col("Status", TEXT, Checkout.status),
            "emergency": _col("Break glass", YES_NO, Checkout.emergency),
            "reason": _col("Reason", TEXT, Checkout.reason),
        },
        (_NOT_PERSONAL,),
        ACCESS_VIEW_ALL,
        Checkout.checked_out_at.desc(),
    ),
    "requests": Dataset(
        "Access requests",
        "Who asked for access, and what became of it.",
        _with_account(AccessRequest, AccessRequest.requester_id).outerjoin(
            _decider, _decider.id == AccessRequest.decided_by
        ),
        {
            **_WHO,
            **_ACCOUNT,
            "time": _col("Asked", TIME, AccessRequest.created_at),
            **_by_time(AccessRequest.created_at),
            "status": _col("Status", TEXT, AccessRequest.status),
            "ticket": _col("Ticket", TEXT, AccessRequest.ticket_ref),
            "reason": _col("Reason", TEXT, AccessRequest.reason),
            "minutes": _col("Minutes asked for", NUMBER, AccessRequest.duration_minutes),
            "decided_by": _col("Decided by", TEXT, _person(_decider)),
            "decided": _col("Decided", TIME, AccessRequest.decided_at),
            "note": _col("Note", TEXT, AccessRequest.decision_note),
            "uses": _col("Times used", NUMBER, AccessRequest.uses),
        },
        (_NOT_PERSONAL,),
        ACCESS_VIEW_ALL,
        AccessRequest.created_at.desc(),
    ),
    "sessions": Dataset(
        "Sessions",
        "Every session through PAMX.",
        _session_source,
        {
            **_SESSION,
            "protocol": _col("Protocol", TEXT, GatewaySession.protocol),
            "time": _col("Started", TIME, GatewaySession.started_at),
            **_by_time(GatewaySession.started_at),
            "ended": _col("Ended", TIME, GatewaySession.ended_at),
            "minutes": _col(
                "Minutes",
                NUMBER,
                cast(
                    func.ceil(extract("epoch", _SESSION_ENDS - GatewaySession.started_at) / 60),
                    _INT,
                ),
            ),
            "status": _col("Status", TEXT, GatewaySession.status),
            "from_address": _col("From address", TEXT, GatewaySession.client_ip),
            "commands": _col("Commands", NUMBER, GatewaySession.commands_count),
            "blocked": _col("Blocked commands", NUMBER, GatewaySession.blocked_count),
            "recorded": _col("Recorded", YES_NO, GatewaySession.recording_path.is_not(None)),
            "close_reason": _col("Why it ended", TEXT, GatewaySession.close_reason),
        },
        (_SESSION_WHERE,),
        SESSIONS_VIEW_ALL,
        GatewaySession.started_at.desc(),
    ),
    "commands": Dataset(
        "Commands",
        "What was typed in terminal sessions.",
        SessionCommand.__table__.join(
            _session_source, GatewaySession.id == SessionCommand.session_id
        ),
        {
            **_SESSION,
            "time": _col("Time", TIME, SessionCommand.occurred_at),
            **_by_time(SessionCommand.occurred_at),
            "command": _col("Command", TEXT, SessionCommand.command),
            "verdict": _col("Verdict", TEXT, SessionCommand.verdict),
        },
        (_SESSION_WHERE,),
        SESSIONS_VIEW_ALL,
        SessionCommand.id.desc(),
    ),
    "people": Dataset(
        "People",
        "Everyone with a PAMX account.",
        User.__table__.outerjoin(CustomRole, CustomRole.id == User.custom_role_id),
        {
            **_WHO,
            "email": _col("E-mail address", TEXT, User.email),
            "role": _col("Role", TEXT, func.coalesce(CustomRole.name, User.role)),
            "active": _col("Active", YES_NO, User.is_active),
            "source": _col("Account from", TEXT, User.auth_source),
            "mfa": _col(
                "Second factor",
                YES_NO,
                exists().where(UserMfa.user_id == User.id, UserMfa.enabled).correlate(User),
            ),
            "last_sign_in": _col("Last sign-in", TIME, User.last_login_at),
            "days_away": _col("Days since sign-in", NUMBER, _days(User.last_login_at)),
            "disabled_reason": _col("Why disabled", TEXT, User.disabled_reason),
            "created": _col("Added", TIME, User.created_at),
        },
    ),
    "members": Dataset(
        "Folder members",
        "Who may do what in which folder.",
        Safe.__table__.join(_origin, _origin.id == Safe.permission_source_id)
        .join(SafeMember, SafeMember.safe_id == _origin.id)
        .outerjoin(
            _member,
            and_(
                SafeMember.principal_type == "user",
                cast(_member.id, Text) == SafeMember.principal_key,
            ),
        ),
        {
            "folder": _col("Folder", TEXT, Safe.name),
            "member_type": _col("Member is a", TEXT, SafeMember.principal_type),
            "member": _col(
                "Member",
                TEXT,
                case((_member.id.is_not(None), _person(_member)), else_=SafeMember.principal_key),
            ),
            "may": _col("May", LIST, SafeMember.permissions),
            "set_on": _col("Set on folder", TEXT, _origin.name),
            "since": _col("Since", TIME, SafeMember.created_at),
        },
        (_NOT_PERSONAL, Safe.is_active),
    ),
    "alerts": Dataset(
        "Security alerts",
        "What PAMX warned about.",
        Alert.__table__,
        {
            "time": _col("Time", TIME, Alert.created_at),
            **_by_time(Alert.created_at),
            "severity": _col("Severity", TEXT, Alert.severity),
            "kind": _col("Kind", TEXT, Alert.kind),
            "message": _col("Message", TEXT, Alert.message),
            "person": _col("Person", TEXT, Alert.actor_name),
            "acknowledged": _col("Acknowledged", TIME, Alert.acknowledged_at),
        },
        order=Alert.created_at.desc(),
    ),
}
