"""ServiceNow, through its Table API.

Incidents, changes, problems, requested items and their tasks all are records of the ``task``
table, so one lookup finds them by number. The login needs to read task and to write
work_notes (role itil), and basic authentication.
"""

from __future__ import annotations

import base64
import json
from typing import Any
from urllib.parse import quote, urlencode

from src.contracts.dto.access.ticket_system_dto import Ticket
from src.transport.tickets.https_client import HttpsClient, TicketSystemError

_FIELDS = "sys_id,number,state,active,short_description,assigned_to.user_name,assigned_to.email"
_TABLE = "/api/now/table/task"


class ServiceNow:
    def __init__(self, http: HttpsClient, username: str, password: str) -> None:
        self._http = http
        token = base64.b64encode(f"{username}:{password}".encode()).decode()
        self._headers = {"Authorization": f"Basic {token}", "Accept": "application/json"}

    async def __aenter__(self) -> ServiceNow:
        return self

    async def __aexit__(self, *_) -> None:
        return None

    async def find(self, number: str) -> Ticket | None:
        query = urlencode(
            {
                "sysparm_query": f"number={number}",
                "sysparm_fields": _FIELDS,
                "sysparm_display_value": "all",
                "sysparm_exclude_reference_link": "true",
                "sysparm_limit": "2",
            }
        )
        status, data = await self._http.call("GET", f"{_TABLE}?{query}", self._headers)
        if status == 404:  # no such record, or none this login may see
            return None
        answer = self._http.checked(status, data)
        rows = answer.get("result") if isinstance(answer, dict) else None
        if not isinstance(rows, list):
            raise TicketSystemError(f"{self._http.host} did not answer like ServiceNow")
        for row in rows:
            if isinstance(row, dict) and self._value(row, "number").upper() == number.upper():
                return self._ticket(row)
        return None

    @staticmethod
    def _value(row: dict[str, Any], field: str, part: str = "value") -> str:
        """Each field comes as what is stored and as what people see."""
        found = row.get(field)
        if isinstance(found, dict):
            found = found.get(part)
        return str(found or "").strip()

    def _ticket(self, row: dict[str, Any]) -> Ticket:
        assignee = self._value(row, "assigned_to.user_name")
        return Ticket(
            number=self._value(row, "number"),
            state=self._value(row, "state", "display_value"),
            open=self._value(row, "active").lower() in ("true", "1"),
            assignee=assignee or self._value(row, "assigned_to.email") or None,
            summary=self._value(row, "short_description")[:300],
            record=self._value(row, "sys_id"),
        )

    async def note(self, ticket: Ticket, text: str) -> None:
        status, data = await self._http.call(
            "PATCH",
            f"{_TABLE}/{quote(ticket.record, safe='')}?sysparm_fields=sys_id",
            {**self._headers, "Content-Type": "application/json"},
            json.dumps({"work_notes": text}).encode(),
        )
        self._http.checked(status, data)
