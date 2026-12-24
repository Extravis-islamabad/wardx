# What things are called

Since 2026-12-25 the console uses everyday names. The API, the database, permission codes and the
audit action codes keep the old ones, so scripts and integrations go on working.

| In the console | In the API and the code |
|---|---|
| Asset | target |
| Credential | account (a stored one; a person's own login is still an account) |
| Get access, give back, "In use now" | check-out, check-in |
| Folder | safe |
| Remote network | site |
| Find assets | discovery |
| Credential type | template |
| Password changes, change scripts | rotation, password changers |
| Blocked commands | command policy |
| Alerts and automation | event rules |
| Activity log | audit trail |
| Emergency access | break-glass |
| Active Directory, two-step sign-in, allowed networks | directory, second step, sign-in networks |

New screens and messages use the left column. The menu (`Frontend/src/constants/menuConfig.tsx`) goes
from daily work, to setting up in the order it is done, to reports and settings; every page there has
a hint in plain words, which the search box finds too.
