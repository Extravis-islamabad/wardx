"""The permissions a custom role can hold, by console module, in words.

``requires`` names what a permission is useless without; saving a role adds it. Codenames
missing here on purpose: ``ADMIN_ONLY`` (either one leads to every other permission),
``profile.self`` (everyone has it) and the direct-grant and app-only codenames.
"""

from __future__ import annotations

from dataclasses import dataclass

from src.core import permissions as p


@dataclass(frozen=True)
class PermissionInfo:
    codename: str
    module: str
    label: str
    description: str
    requires: tuple[str, ...] = ()


CATALOG: tuple[PermissionInfo, ...] = (
    PermissionInfo(p.DASHBOARD_VIEW, "Overview", "See the dashboard", "Counters and charts."),
    PermissionInfo(
        p.CLUSTER_VIEW,
        "Overview",
        "See system health",
        "Scheduler, database replication and gateway nodes.",
        (p.DASHBOARD_VIEW,),
    ),
    PermissionInfo(
        p.INVENTORY_VIEW,
        "Vault",
        "Open the vault",
        "Folders and accounts the person is a member of, targets, and password rotation.",
    ),
    PermissionInfo(
        p.INVENTORY_MANAGE,
        "Vault",
        "Manage accounts and targets",
        "Add, edit and delete them, and start a rotation. Folder membership still applies.",
        (p.INVENTORY_VIEW,),
    ),
    PermissionInfo(
        p.TEMPLATES_MANAGE,
        "Vault",
        "Manage templates",
        "Define which fields each kind of account has. Opens no account by itself.",
        (p.INVENTORY_VIEW,),
    ),
    PermissionInfo(
        p.SAFES_MANAGE,
        "Vault",
        "Manage folders",
        "Create and move folders, set their policies and members. Opens no account by itself.",
        (p.INVENTORY_VIEW,),
    ),
    PermissionInfo(
        p.ACCESS_USE,
        "Access",
        "Use accounts",
        "Request access, check out and connect, where a folder allows it.",
        (p.INVENTORY_VIEW,),
    ),
    PermissionInfo(
        p.ACCESS_APPROVE,
        "Access",
        "Work the approval queue",
        "Opens requests on the queue. Deciding one also needs 'approve' on its folder.",
        (p.ACCESS_USE,),
    ),
    PermissionInfo(
        p.ACCESS_VIEW_ALL,
        "Access",
        "See everyone's requests and check-outs",
        "Without it, a person sees only their own.",
    ),
    PermissionInfo(
        p.ACCESS_REVOKE,
        "Access",
        "End someone's check-out",
        "Returns an account another person holds.",
        (p.ACCESS_VIEW_ALL,),
    ),
    PermissionInfo(
        p.SESSIONS_VIEW_ALL,
        "Sessions",
        "See everyone's sessions",
        "Includes the recordings and typed commands.",
    ),
    PermissionInfo(
        p.SESSIONS_TERMINATE,
        "Sessions",
        "End a live session",
        "Disconnects the person at once.",
        (p.SESSIONS_VIEW_ALL,),
    ),
    PermissionInfo(p.COMMANDS_VIEW, "Sessions", "See command rules", "Includes the rule tester."),
    PermissionInfo(
        p.POLICY_MANAGE,
        "Sessions",
        "Change command rules",
        "Which commands are blocked in sessions.",
        (p.COMMANDS_VIEW,),
    ),
    PermissionInfo(
        p.AUDIT_VIEW,
        "Audit",
        "See the audit trail",
        "Every action of every person, security alerts, and the CSV export.",
    ),
    PermissionInfo(
        p.ALERTS_ACKNOWLEDGE,
        "Audit",
        "Acknowledge alerts",
        "Marks a security alert as handled.",
        (p.AUDIT_VIEW,),
    ),
    PermissionInfo(
        p.USERS_MANAGE,
        "People",
        "Manage people",
        "Add, disable and reset people who hold no more permissions than this person.",
    ),
    PermissionInfo(
        p.APPS_MANAGE,
        "People",
        "Manage applications",
        "Identities that fetch credentials through the API.",
    ),
)

_BY_CODENAME = {info.codename: info for info in CATALOG}
GRANTABLE: frozenset[str] = frozenset(_BY_CODENAME)


def with_requirements(codenames: frozenset[str]) -> frozenset[str]:
    """The set plus everything its members need, and what every person has."""
    out: set[str] = {p.PROFILE_SELF}
    todo = list(codenames)
    while todo:
        name = todo.pop()
        if name not in out:
            out.add(name)
            todo.extend(_BY_CODENAME[name].requires)
    return frozenset(out)
