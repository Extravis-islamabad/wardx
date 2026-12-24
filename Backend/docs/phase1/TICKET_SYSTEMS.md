# Ticket systems (2026-12-25)

Console: Setup → Ticket systems (`policy.manage`), and "Look tickets up in" in a folder's approval
policy (`safes.manage`). Tables: `access.ticket_systems`, `access.ticket_notes`
(`047_ticket_systems.sql`). Supported: ServiceNow, and BMC Remedy / Helix ITSM.

A folder that asks for a ticket number can name a system. A request for access then needs a ticket
that has the folder's format, exists there, is open and, if the system is set that way, is assigned
to the person asking (their user name or e-mail address; `CORP\ali` counts as `ali`).

- **No answer, no access.** When the system is down or refuses the login, the request is refused and
  the system's row says why. An administrator can switch the system off; then only the format is
  checked. That is audited. Break glass does not ask for tickets.
- **Open** means `active` in ServiceNow, and in Remedy any status that is not in the form's list of
  closed ones. PAMX does not check a change's approval or its planned time.
- The ticket is checked once, when access is asked for, not again at check-out.
- **Written on the ticket:** the request, and its approval or denial, with names but without the
  reason. The scheduler does it every 15 seconds. A failure is tried again after 1, 5 and 30
  minutes, then 2, 8 and 16 hours, and is then dropped and audited (`ticket_system.note_failed`).
  A note can appear twice if PAMX stops right after writing it.
- **Address:** only `https://`, redirects are not followed, and this machine and link-local
  addresses are refused. A private certificate authority can be given as PEM; it then replaces the
  public ones for this system.
- The password is sealed in the vault. A change of address, user name, authority or kind needs it
  again, so that it cannot be sent somewhere else.
- Ticket numbers may have letters, digits, `-` and `_`, so nothing in them changes the query.

## ServiceNow

Basic authentication on the Table API. The user needs to read `task` and to write `work_notes`
(role `itil`, for example). Every kind of ticket that extends `task` is found by its number:
incidents, changes, problems, requested items.

## BMC Remedy

The AR System REST API: `/api/jwt/login`, then `/api/arsys/v1/entry/...`. The user needs a licence
that may read the forms below and add work logs.

| Numbers | Form | Number | Status | Assignee | Closed | Work log |
|---|---|---|---|---|---|---|
| `INC` | HPD:Help Desk | Incident Number | Status | Assignee Login ID | Resolved, Closed, Cancelled | HPD:WorkLog |
| `CRQ` | CHG:Infrastructure Change | Infrastructure Change ID | Change Request Status | ASLOGID | Draft, Rejected, Completed, Closed, Cancelled | CHG:WorkLog |

"Our forms or fields have other names" changes them and adds others.

**Not tried on real systems yet**, only on a simulator (`tests/integration/fake_tickets.py`). The
public BMC documentation does not give the names for changes nor the assignee fields; those in the
table are from experience. "Look up" on a real incident and a real change shows whether they are
right: a missing field is named in the answer. The first work log needs a look as well.
