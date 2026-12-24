# Event rules (2026-12-24)

Console: Setup → Event rules. Permissions: `policy.manage` and `audit.view`, because
notifications and web calls repeat the audit trail. Tables: `notify.event_rules`,
`notify.event_cursor`, `notify.event_tasks` (`037_event_rules.sql`).

A rule names audit actions (`secret.reveal`, `session.*`), and may ask for a result and a folder
(with the folders below it). What it can do:

| Does | How |
|---|---|
| Tell people | A notification in PAMX, one per rule and look, however many events matched. Only people who may see the audit trail. With a [mail server](MAIL.md) it is mailed too. |
| Call a web address | An HTTPS POST with the events as JSON, up to 100 at a time, and a `text` line for chat tools. The events' `details` are left out. |
| Change the account's password | A normal rotation request with the note "Event rule ...". The target has to allow rotation. |

- The scheduler looks every 10 seconds. Every event is seen once, whatever happens to the process;
  a web call can arrive twice when PAMX stops right after sending it (compare `seq`).
- Rules never act on the past: a new rule starts with what happens next.
- `*` leaves out page views; `targets.view` or `*.view` asks for them.
- A rule works with the rights of whoever saved it last. When that person is disabled or loses
  one of the permissions, it rests and says so.
- A password change follows only events that succeeded, and never those that password changes
  write themselves. A rule's own failures set off no rule.

## Web calls

- Only `https://`, with a certificate the system trusts. A private certificate authority does not
  work yet. Redirects are not followed.
- This machine and link-local addresses are refused, checked on the address connected to.
  Private networks are allowed: that is where a SIEM usually is.
- The whole address is sealed in the vault, because it often holds a token. Only the host is shown.
- A failed call is tried again after 1, 5 and 30 minutes, then 2, 8 and 16 hours. After that it is
  dropped, and the rule's owner is told.
