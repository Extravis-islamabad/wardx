"""How audit events look to a SIEM."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

from src.contracts.dto.audit.audit_event_dto import AuditEventDTO
from src.transport.syslog import formats
from src.transport.syslog.sender import cut


def event(**changes) -> AuditEventDTO:
    values = {
        "seq": 7,
        "id": uuid.UUID(int=1),
        "occurred_at": datetime(2026, 12, 5, 8, 9, 10, 250000, UTC),
        "actor_id": uuid.UUID(int=2),
        "actor_name": "ali=x\\y",
        "action": "secret.reveal",
        "object_type": "account",
        "object_id": uuid.UUID(int=3),
        "outcome": "success",
        "source_ip": "10.1.2.3",
        "details": {"reason": "line one\nCEF:0|forged|", "n": 1},
        "prev_hash": "p",
        "hash": "abc",
        "object_name": "root on db|1",
        **changes,
    }
    return AuditEventDTO(**values)


def write(kind: str, **changes) -> str:
    return formats.message(
        kind, event(**changes), company="acme", folder="Servers", node="pamx 1"
    ).decode()


def test_cef():
    said = write("cef")
    assert said.startswith(
        "<110>Dec  5 08:09:10 pamx-1 CEF:0|PAMX|PAMX|1.0|secret.reveal|secret.reveal|3|"
        "rt=1796458150250 externalId=7 act=secret.reveal outcome=success suser=ali\\=x\\\\y "
    )
    assert " src=10.1.2.3 " in said and "cs2Label=Object cs2=root on db|1 " in said
    assert "cs3=Servers" in said and "cs6=abc" in said
    assert "\n" not in said  # nobody can write a line of their own


def test_cef_of_a_failure_from_ipv6():
    said = write("cef", outcome="failure", source_ip="fd00::1", object_name=None)
    assert said.startswith("<108>") and "|5|rt=" in said
    assert " src=" not in said and "c6a2Label=Source IPv6 Address c6a2=fd00::1" in said
    assert f"cs2={uuid.UUID(int=3)}" in said
    assert "|9|rt=" in write("cef", action="secret.emergency_reveal")


def test_leef():
    said = write("leef", details={"a": "tab\there"})
    head, rest = said.split("|secret.reveal|", 1)
    assert head == "<110>Dec  5 08:09:10 pamx-1 LEEF:1.0|PAMX|PAMX|1.0"
    found = dict(pair.split("=", 1) for pair in rest.split("\t"))
    assert found["usrName"] == "ali=x\\y" and found["src"] == "10.1.2.3" and found["sev"] == "3"
    assert json.loads(found["details"]) == {"a": "tab\there"}


def test_json():
    said = write("json")
    head, body = said.split(" - secret.reveal - ", 1)
    assert head == "<110>1 2026-12-05T08:09:10.250000Z pamx-1 PAMX"
    found = json.loads(body)
    assert found["person"] == "ali=x\\y" and found["folder"] == "Servers" and found["seq"] == 7
    assert "\n" not in said


def test_datagrams_are_cut_between_letters():
    assert len(cut("é".encode() * 5000)) == 8000
    assert cut(b"x" + "é".encode() * 5000).decode().endswith("é")
