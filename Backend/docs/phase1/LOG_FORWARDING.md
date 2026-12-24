# Sending the audit trail to a SIEM

**Setup → Log forwarding.** Permissions: `policy.manage` and `audit.view`, because a log server gets
the audit trail. Table: `notify.log_receivers` (`052_log_receivers.sql`). Several servers can be set
up; each company keeps its own.

| Sent over | |
|---|---|
| TLS (6514) | Encrypted, and the server's certificate is checked. A certificate authority of your own can be given. |
| TCP (514) | Not encrypted: only inside a network you trust. |
| UDP (514) | Not encrypted, and lost events go unnoticed. Long events are cut at 8,000 bytes. |

| Written as | For | Header |
|---|---|---|
| CEF | ArcSight, Microsoft Sentinel, most others | RFC 3164, UTC |
| LEEF 1.0 | IBM QRadar | RFC 3164, UTC |
| JSON | Splunk, Elastic, your own | RFC 5424 |

Over TCP and TLS each event is a line. Servers that want octet counting (RFC 6587) can have it.

- The scheduler looks every 5 seconds. A new server gets what happens from then on, or the whole
  trail if asked.
- **Nothing is lost while a server is away.** Each has its own place in the trail; PAMX tries again
  every minute and then sends all it missed, in order. After 15 minutes whoever saved it last is
  told, and `log_receiver.failing` is on the trail.
- Syslog has no receipts. Over TCP and TLS a lot of up to 500 events that broke off is sent again whole, so
  an event can arrive twice: compare `externalId` / `seq`. An event sent to a server that accepts it
  and then loses it is gone; "send the whole audit trail again" helps then.
- Opened pages (`*.view`) are left out unless asked for.
- PAMX itself and link-local addresses are refused as a destination; private networks are allowed.

## What is in an event

| | CEF | LEEF | JSON |
|---|---|---|---|
| Action, such as `secret.reveal` | event class, `act` | event ID | `action` |
| Person | `suser`, `suid` | `usrName` | `person`, `person_id` |
| From | `src`, IPv6 in `c6a2` | `src` | `source_ip` |
| Result | `outcome` | `outcome` | `outcome` |
| Time | `rt` | `devTime` | `time` |
| What it is about | `cs1`, `cs2` | `cat`, `resource` | `object_*` |
| Folder | `cs3` | `folder` | `folder` |
| Details, as JSON | `cs4` | `details` | `details` |
| Company | `cs5` | `company` | `company` |
| Hash of the audit chain | `cs6` | `auditHash` | `hash` |

Severity is 3, 5 for what failed, and more for some: 9 for a break-glass reveal, 8 for a blocked
command or a removed log server. Secrets are never in the audit trail, so never in here.

## Tried, and not tried

Tested against servers made for the tests (TCP, TLS, UDP). Not yet against a real SIEM.
