# Scheduled reports (2026-12-24)

Console: Activity → Reports. Permission: `audit.view`, because reports hold what the audit trail
holds. Tables: schema `reports` (`036_report_schedules.sql`).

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
- Recipients get a notification in PAMX. There is no e-mail.
- Making and downloading a report are audited with the file's SHA-256, so a copy can be compared
  with what PAMX made.
