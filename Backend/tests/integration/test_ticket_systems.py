"""Tickets that have to exist in ServiceNow or BMC Remedy before access can be asked for."""

from __future__ import annotations

import pytest

from src.dependencies.tickets import write_ticket_notes
from src.transport import webhook
from tests.integration.approvals_support import (
    APPROVER_PERMS,
    REQUESTER_PERMS,
    approval_safe,
    decide,
    person,
    request_access,
    run_sql,
    set_policy,
)
from tests.integration.fake_tickets import LOGIN, FakeTickets, record
from tests.integration.safes_support import tag

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
async def server(monkeypatch):
    monkeypatch.setattr(webhook, "refused", lambda _: False)
    async with FakeTickets() as fake:
        yield fake
    await run_sql(
        "UPDATE inventory.safes SET ticket_system_id = NULL WHERE ticket_system_id IS NOT NULL"
    )
    await run_sql("DELETE FROM access.ticket_systems")


def body(server, kind="servicenow", **more) -> dict:
    return {
        "name": f"tickets-{tag()}",
        "kind": kind,
        "url": server.url,
        "username": LOGIN[0],
        "password": LOGIN[1],
        "ca_pem": server.cert.cert_pem,
        **more,
    }


async def add(client, admin, server, kind="servicenow", expect=201, **more) -> dict:
    resp = await client.post("/ticket-systems", headers=admin, json=body(server, kind, **more))
    assert resp.status_code == expect, resp.text
    return resp.json().get("data")


async def folder(client, admin, make_user, system) -> dict:
    lab = await approval_safe(
        client, admin, make_user, ticket_mode="required", ticket_system_id=system["id"]
    )
    lab["requester"] = await person(client, make_user, admin, lab["safe_id"], REQUESTER_PERMS)
    lab["approver"] = await person(client, make_user, admin, lab["safe_id"], APPROVER_PERMS)
    return lab


async def ask(client, lab, ticket, expect=201) -> dict:
    resp = await request_access(client, lab["requester"]["headers"], lab["account"]["id"], ticket)
    assert resp.status_code == expect, resp.text
    return resp.json()["data"] if expect == 201 else resp.json()["error"]


async def shown(client, admin, system) -> dict:
    rows = (await client.get("/ticket-systems", headers=admin)).json()["data"]
    return next(r for r in rows if r["id"] == system["id"])


@pytest.mark.parametrize(
    ("kind", "number", "closed"),
    [
        ("servicenow", "CHG0030001", "Closed"),
        ("remedy", "INC000000000604", "Resolved"),
        ("remedy", "CRQ000000000011", "Completed"),
    ],
)
async def test_only_open_tickets_open_the_door_and_the_outcome_is_written_on_them(
    client, admin, make_user, server, kind, number, closed
):
    system = await add(client, admin, server, kind)
    lab = await folder(client, admin, make_user, system)
    server.tickets[number] = record(number)
    server.tickets[number[:-1] + "9"] = record(number[:-1] + "9", closed, active=False)

    assert "has no ticket" in (await ask(client, lab, number[:-1] + "8", 422))["message"]
    assert f"not open ({closed})" in (await ask(client, lab, number[:-1] + "9", 422))["message"]
    req = await ask(client, lab, number.lower())
    assert req["ticket_ref"] == number
    assert (await decide(client, lab["approver"]["headers"], req["id"])).status_code == 200

    assert await write_ticket_notes() == 2
    assert [n for n, _ in server.notes] == [number, number]
    asked, approved = (text for _, text in server.notes)
    assert "asked for access" in asked and lab["account"]["username"] in asked
    assert f"approved access of {lab['requester']['user']['username']}" in approved
    assert await write_ticket_notes() == 0
    if kind == "remedy":
        assert server.logged_out == sum("login" in c for c in server.calls)
    assert (await shown(client, admin, system))["last_problem"] is None


async def test_a_number_cannot_change_the_question(client, admin, make_user, server):
    lab = await folder(client, admin, make_user, await add(client, admin, server))
    server.tickets["CHG1"] = record("CHG1")
    for bad in ("CHG1^ORactive=true", "CHG1 OR 1=1", 'CHG1"', "CHG1'", "CHG1&x=1", "CHG1%5E"):
        assert (await ask(client, lab, bad, 422))["code"] == "invalid_ticket"
    assert server.calls == []


async def test_the_ticket_can_have_to_be_the_requesters_own(client, admin, make_user, server):
    system = await add(client, admin, server, assigned_only=True)
    lab = await folder(client, admin, make_user, system)
    name = lab["requester"]["user"]["username"]
    server.tickets["CHG1"] = record("CHG1", who="somebody.else")
    server.tickets["CHG2"] = record("CHG2")
    server.tickets["CHG3"] = record("CHG3", who=f"CORP\\{name.upper()}")
    for other in ("CHG1", "CHG2"):
        assert "not assigned to you" in (await ask(client, lab, other, 422))["message"]
    await ask(client, lab, "CHG3")


async def test_no_answer_means_no_access_until_an_administrator_says_so(
    client, admin, make_user, server
):
    system = await add(client, admin, server)
    lab = await folder(client, admin, make_user, system)
    server.tickets["CHG1"] = record("CHG1")
    for code in (500, 302, 401):
        server.codes[:] = [code]
        error = await ask(client, lab, "CHG1", 503)
        assert error["code"] == "ticket_system_unavailable" and str(code) in error["message"]
    assert "401" in (await shown(client, admin, system))["last_problem"]

    off = {**body(server), "name": system["name"], "password": None, "enabled": False}
    resp = await client.put(f"/ticket-systems/{system['id']}", headers=admin, json=off)
    assert resp.status_code == 200, resp.text
    calls = len(server.calls)
    await ask(client, lab, "CHG-ANY")
    assert len(server.calls) == calls


async def test_a_note_is_tried_again_later(client, admin, make_user, server):
    system = await add(client, admin, server)
    lab = await folder(client, admin, make_user, system)
    server.tickets["CHG1"] = record("CHG1")
    await ask(client, lab, "CHG1")
    server.codes[:] = [500]
    await write_ticket_notes()
    assert server.notes == []
    assert "Writing on CHG1" in (await shown(client, admin, system))["last_problem"]
    await run_sql("UPDATE access.ticket_notes SET next_at = NOW()")
    await write_ticket_notes()
    assert len(server.notes) == 1


async def test_remedy_names_can_differ_and_wrong_ones_are_named(client, admin, server):
    forms = (await client.get("/ticket-systems/remedy-forms", headers=admin)).json()["data"]
    forms[0]["status_field"] = "Stage"
    system = await add(client, admin, server, "remedy", forms=forms)
    server.tickets["INC1"] = record("INC1")
    path = f"/ticket-systems/{system['id']}/test"
    resp = await client.post(path, headers=admin, json={"ticket": "INC1"})
    assert resp.status_code == 503 and "has no field Stage" in resp.text
    resp = await client.post(path, headers=admin, json={"ticket": "PBI1"})
    assert resp.status_code == 422 and "INC, CRQ" in resp.text
    forms[0]["form"] = "HPD:Help Desk' OR '1'='1"
    await add(client, admin, server, "remedy", 422, forms=forms)


async def test_keeping_systems(client, admin, make_user, server):
    system = await add(client, admin, server)
    assert "password" not in system and LOGIN[1] not in str(system)
    user = await make_user(f"u{tag()}")
    assert (await client.get("/ticket-systems", headers=user)).status_code == 403
    assert (await client.get("/ticket-systems/options", headers=user)).status_code == 403
    options = (await client.get("/ticket-systems/options", headers=admin)).json()["data"]
    assert {"id": system["id"], "name": system["name"], "enabled": True} in options

    server.tickets["CHG1"] = record("CHG1", who="ali")
    path = f"/ticket-systems/{system['id']}"
    found = await client.post(f"{path}/test", headers=admin, json={"ticket": "chg1"})
    assert found.json()["data"]["assignee"] == "ali" and found.json()["data"]["open"]
    none = await client.post(f"{path}/test", headers=admin, json={"ticket": "CHG2"})
    assert none.json()["data"]["found"] is False

    # The stored password never goes to an address it was not given for.
    moved = {**body(server), "password": None, "url": "https://elsewhere.example"}
    assert (await client.put(path, headers=admin, json=moved)).status_code == 422
    for bad in ({"url": "http://snow.example"}, {"ca_pem": "nonsense"}, {"password": None}):
        await add(client, admin, server, expect=422, **bad)

    lab = await folder(client, admin, make_user, system)
    assert (await client.delete(path, headers=admin)).status_code == 409
    gone = await set_policy(
        client,
        admin,
        lab["safe_id"],
        levels=[{"required_approvals": 1}],
        ticket_system_id="00000000-0000-0000-0000-000000000001",
    )
    assert gone.status_code == 422
    assert (
        await set_policy(client, admin, lab["safe_id"], levels=[{"required_approvals": 1}])
    ).status_code == 200
    assert (await client.delete(path, headers=admin)).status_code == 200


async def test_an_untrusted_certificate_is_refused(client, admin, server):
    system = await add(client, admin, server, ca_pem=None)
    resp = await client.post(
        f"/ticket-systems/{system['id']}/test", headers=admin, json={"ticket": "CHG1"}
    )
    assert resp.status_code == 503 and "not trusted" in resp.text
    assert server.calls == []
