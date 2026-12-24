"""Audit events the way log systems read them: CEF, LEEF, or JSON.

CEF (ArcSight, Microsoft Sentinel, Splunk) and LEEF (IBM QRadar) follow the old syslog header
their descriptions ask for (RFC 3164, in UTC; the exact time is in a field of its own). JSON
comes in RFC 5424.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import UTC
from ipaddress import IPv4Address, ip_address
from typing import Any

from src.contracts.dto.audit.audit_event_dto import AuditEventDTO

VERSION = "1.0"
_FACILITY = 13  # log audit
_INFO, _WARNING = 6, 4
# 0 to 10, for what deserves a look whatever its outcome.
_SEVERITY = {
    "secret.emergency_reveal": 9,
    "session.command_blocked": 8,
    "event_rule.delete": 6,
    "log_receiver.delete": 8,
    "log_receiver.update": 6,
    "mfa.reset": 6,
    "user.grant": 7,
    "access.denied": 6,
}
_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
_CONTROL = re.compile(r"[\x00-\x1f\x7f\x85\u2028\u2029]+")


def severity(event: AuditEventDTO) -> int:
    return max(_SEVERITY.get(event.action, 3), 5 if event.outcome == "failure" else 0)


def fields(event: AuditEventDTO, company: str, folder: str | None) -> dict[str, Any]:
    return {
        "seq": event.seq,
        "id": str(event.id),
        "time": event.occurred_at.astimezone(UTC).isoformat(),
        "company": company,
        "person": event.actor_name or "system",
        "person_id": str(event.actor_id) if event.actor_id else None,
        "action": event.action,
        "outcome": event.outcome,
        "severity": severity(event),
        "object_type": event.object_type,
        "object_id": str(event.object_id) if event.object_id else None,
        "object_name": event.object_name,
        "folder": folder,
        "source_ip": event.source_ip,
        "details": event.details,
        # Compared with PAMX's own trail, it shows whether either was changed.
        "hash": event.hash,
    }


def _millis(event: AuditEventDTO) -> int:
    return int(event.occurred_at.timestamp() * 1000)


def _v4(address: str | None) -> bool:
    try:
        return isinstance(ip_address(address or ""), IPv4Address)
    except ValueError:
        return False


def _one_line(value: Any) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return _CONTROL.sub(" ", text).strip()


def _cef_value(value: Any) -> str:
    return _one_line(value).replace("\\", "\\\\").replace("=", "\\=")


def cef(event: AuditEventDTO, f: dict[str, Any]) -> str:
    v4 = _v4(event.source_ip)
    found: list[tuple[str, Any]] = [
        ("rt", str(_millis(event))),
        ("externalId", str(event.seq)),
        ("act", event.action),
        ("outcome", event.outcome),
        ("suser", f["person"]),
        ("suid", f["person_id"]),
        ("src", event.source_ip if v4 else None),
    ]
    labelled = [
        ("c6a2", "Source IPv6 Address", None if v4 else event.source_ip),
        ("cs1", "Object type", event.object_type),
        ("cs2", "Object", f["object_name"] or f["object_id"]),
        ("cs3", "Folder", f["folder"]),
        ("cs4", "Details", event.details or None),
        ("cs5", "Company", f["company"]),
        ("cs6", "Audit hash", event.hash),
    ]
    for key, label, value in labelled:
        if value:
            found += [(f"{key}Label", label), (key, value)]
    head = re.sub(r"([\\|])", r"\\\1", _one_line(event.action))
    pairs = " ".join(f"{k}={_cef_value(v)}" for k, v in found if v)
    return f"CEF:0|PAMX|PAMX|{VERSION}|{head}|{head}|{severity(event)}|{pairs}"


def leef(event: AuditEventDTO, f: dict[str, Any]) -> str:
    found = {
        "devTime": str(_millis(event)),
        "usrName": f["person"],
        "src": event.source_ip,
        "sev": str(severity(event)),
        "cat": event.object_type,
        "outcome": event.outcome,
        "resource": f["object_name"] or f["object_id"],
        "folder": f["folder"],
        "company": f["company"],
        "seq": str(event.seq),
        "details": event.details or None,
        "auditHash": event.hash,
    }
    # Tabs part the fields; _one_line leaves none inside them.
    pairs = "\t".join(f"{k}={_one_line(v)}" for k, v in found.items() if v)
    return f"LEEF:1.0|PAMX|PAMX|{VERSION}|{_one_line(event.action).replace('|', '_')}|{pairs}"


def _message(kind: str, event: AuditEventDTO, f: dict[str, Any], node: str) -> str:
    pri = _FACILITY * 8 + (_WARNING if event.outcome == "failure" else _INFO)
    at = event.occurred_at.astimezone(UTC)
    if kind == "json":
        body = json.dumps(f, ensure_ascii=False)
        stamp = at.strftime("%Y-%m-%dT%H:%M:%S.%f") + "Z"
        return f"<{pri}>1 {stamp} {node} PAMX - {event.action[:32]} - {body}"
    write: Callable[..., str] = cef if kind == "cef" else leef
    stamp = f"{_MONTHS[at.month - 1]} {at.day:>2} {at:%H:%M:%S}"
    return f"<{pri}>{stamp} {node} {write(event, f)}"


def message(
    kind: str, event: AuditEventDTO, *, company: str, folder: str | None, node: str
) -> bytes:
    node = re.sub(r"[^\x21-\x7e]", "-", node)[:255] or "pamx"
    return _message(kind, event, fields(event, company, folder), node).encode()
