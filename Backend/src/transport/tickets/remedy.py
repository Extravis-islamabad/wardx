"""BMC Remedy and Helix ITSM, through the AR System REST API.

Which form holds a ticket follows from how its number starts. Form and field names are
settings (``DEFAULT_FORMS``), because sites change them and versions differ.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote, urlencode

from src.contracts.dto.access.ticket_system_dto import Ticket
from src.transport.tickets.https_client import HttpsClient, TicketSystemError, UnknownNumber

DEFAULT_FORMS: list[dict[str, Any]] = [
    {
        "prefix": "INC",
        "form": "HPD:Help Desk",
        "number_field": "Incident Number",
        "status_field": "Status",
        "assignee_field": "Assignee Login ID",
        "closed": ["Resolved", "Closed", "Cancelled"],
        "log_form": "HPD:WorkLog",
    },
    {
        "prefix": "CRQ",
        "form": "CHG:Infrastructure Change",
        "number_field": "Infrastructure Change ID",
        "status_field": "Change Request Status",
        "assignee_field": "ASLOGID",
        "closed": ["Draft", "Rejected", "Completed", "Closed", "Cancelled"],
        "log_form": "CHG:WorkLog",
    },
]
_ENTRY = "/api/arsys/v1/entry/"


class Remedy:
    def __init__(
        self, http: HttpsClient, username: str, password: str, forms: list[dict[str, Any]]
    ) -> None:
        self._http = http
        self._login = {"username": username, "password": password}
        self._forms = forms or DEFAULT_FORMS
        self._headers: dict[str, str] = {}

    async def __aenter__(self) -> Remedy:
        status, data = await self._http.call(
            "POST",
            "/api/jwt/login",
            {"Content-Type": "application/x-www-form-urlencoded"},
            urlencode(self._login).encode(),
        )
        token = data.decode("ascii", "replace").strip()
        if not 200 <= status < 300:
            self._http.checked(status, b"")
        if not token or not token.isprintable() or " " in token or token.startswith("<"):
            raise TicketSystemError(f"{self._http.host} did not answer like Remedy")
        self._headers = {"Authorization": f"AR-JWT {token}", "Accept": "application/json"}
        return self

    async def __aexit__(self, *_) -> None:
        try:
            await self._http.call("POST", "/api/jwt/logout", self._headers)
        except TicketSystemError:
            pass  # the token ends by itself

    def _form(self, number: str) -> dict[str, Any]:
        for form in self._forms:
            if number.upper().startswith(form["prefix"].upper()):
                return form
        starts = ", ".join(f["prefix"] for f in self._forms)
        raise UnknownNumber(f"Ticket numbers start with one of: {starts}")

    async def find(self, number: str) -> Ticket | None:
        form = self._form(number)
        wanted = [form["number_field"], form["status_field"]]
        wanted += [form["assignee_field"]] if form.get("assignee_field") else []
        query = urlencode(
            {
                "q": f"'{form['number_field']}'=\"{number}\"",
                "fields": f"values({','.join(wanted)})",
                "limit": "2",
            },
            quote_via=quote,
        )
        path = f"{_ENTRY}{quote(form['form'], safe='')}?{query}"
        status, data = await self._http.call("GET", path, self._headers)
        if status == 404:
            raise TicketSystemError(f"{self._http.host} has no form {form['form']}")
        answer = self._http.checked(status, data)
        entries = answer.get("entries") if isinstance(answer, dict) else None
        if not isinstance(entries, list):
            raise TicketSystemError(f"{self._http.host} did not answer like Remedy")
        for entry in entries:
            values = entry.get("values") if isinstance(entry, dict) else None
            if (
                isinstance(values, dict)
                and str(values.get(form["number_field"]) or "").upper() == number.upper()
            ):
                return self._ticket(form, wanted, values)
        return None

    def _ticket(self, form: dict[str, Any], wanted: list[str], values: dict[str, Any]) -> Ticket:
        for field in wanted:
            if field not in values:
                raise TicketSystemError(f"{form['form']} has no field {field}")
        state = str(values[form["status_field"]] or "").strip()
        closed = {s.strip().lower() for s in form["closed"]}
        return Ticket(
            number=str(values[form["number_field"]]),
            state=state,
            open=bool(state) and state.lower() not in closed,
            assignee=str(values.get(form.get("assignee_field")) or "").strip() or None,
            summary="",
            record=form["prefix"],
        )

    async def note(self, ticket: Ticket, text: str) -> None:
        form = self._form(ticket.number)
        values = {
            form["number_field"]: ticket.number,
            "Work Log Type": "General Information",
            "Description": "PAMX",
            "Detailed Description": text,
        }
        status, data = await self._http.call(
            "POST",
            f"{_ENTRY}{quote(form['log_form'], safe='')}",
            {**self._headers, "Content-Type": "application/json"},
            json.dumps({"values": values}).encode(),
        )
        self._http.checked(status, data)
