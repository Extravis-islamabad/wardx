# Scheduled reports (2026-12-24)

Console: Activity → Reports. Permission: `audit.view`, because reports hold what the audit trail
holds. Tables: schema `reports` (`036_report_schedules.sql`, `048_custom_reports.sql`).

| Report | Covers | Holds |
|---|---|---|
| All activity | The last whole day, seven days or calendar month | Every audit event except page views |
| Password use | The same | Who checked out, saw or used which account, and applications that fetched one |
| Folder access | The moment it is made | Every member of every folder, what they may do, and the folder it is set on |
| Password health | The moment it is made | Age, last change and last check of every password, and its risks |

- Times and days follow the schedule's own time zone, taken from the browser that saved it.
- The scheduler looks for due reports every 20 seconds. One missed while PAMX was down is made once
  when it is back.
- A report holds at most 50,000 rows, the newest, and says so when there were more. The newest 30
  files of each schedule are kept; removing a schedule removes its files.
- It runs with the rights of whoever saved it last. When that person is disabled or may no longer
  see the audit trail, it stops and says so.
- Recipients get a notification in PAMX. With a [mail server](MAIL.md) it is
  mailed too, without the report itself.
- Making and downloading a report are audited with the file's SHA-256, so a copy can be compared
  with what PAMX made.

## Custom reports (2026-12-25)

"Build a report" puts one together without SQL: what it is about, which columns, which rows (up to
20 conditions, all of which have to hold), sorted, and if wanted with rows that are alike counted.
Twelve ready-made ones are there to start from. A report can be looked at (the first 200 rows),
downloaded as CSV (up to 50,000), saved, and made on a schedule ("Custom report").

| About | Needs, on top of `audit.view` |
|---|---|
| Audit trail (without page views), accounts, targets, people, folder members, security alerts | - |
| Check-outs, access requests | `access.view_all` |
| Sessions, commands | `sessions.view_all` |

- The permission is asked of whoever looks, saves or downloads, also for files a schedule made. A
  schedule works with the rights of whoever saved it.
- Only the columns in `repositories/reports/custom_catalog.py` can be asked for. Password hashes and
  secrets are not among them, and personal folders are left out. To offer more, add a column there;
  the tests run every column and every condition by themselves.
- "In the last ... days" counts back from the moment the report is made, also on a schedule. Days,
  months and hours follow the time zone of the browser that built the report.
- A report that takes longer than 30 seconds is stopped.
- Saved reports are there for everyone who may see reports. Looking at one, downloading one and
  every change are audited.
