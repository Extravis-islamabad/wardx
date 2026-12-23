# Remote desktop in the browser (2026-12-24)

"Open session" on an account of an RDP target opens the desktop in a new tab. PAMX signs in
with the stored password; the browser receives only the picture.

```
browser ──WebSocket──> web (nginx) ──> gateway :8742 ──> guacd :4822 ──RDP──> target
```

guacd is Apache Guacamole's daemon, pinned to 1.6.0 (older versions have known holes).

## Opening

1. The console asks the API for a ticket (`POST /accounts/{id}/desktop`). It works once, for 30
   seconds, from the same address, and only its hash is stored (`access.desktop_tickets`).
2. The gateway takes the ticket and applies the same rules as an SSH session
   (`src/gateway/broker.py`): role, MFA, folder rights ("use" or "retrieve"), approval,
   exclusive check-outs, emergency holds. A ticket is not a grant: rights are checked again.
3. It reads the certificate the target presents, before any password leaves. The first one is
   pinned; a different one later ends the session, raises an alert, and has to be accepted under
   Targets. Windows replaces its own certificate about every six months, so expect that then.
   guacd is told to accept only that certificate, so it cannot be swapped in between.
4. A host that offers only the old RDP encryption is refused: there is nothing to check.

`DOMAIN\user` and `user@domain` both work as user names.

## During

- The browser may send keys, pointer and window size. Clipboard, files, printing and sound are
  off in both directions.
- Kill, check-out expiry, a disabled user and a suspended company end the session within
  seconds, as with SSH.
- Command rules do not apply: a desktop has no command lines.

## Recording

Everything drawn is recorded, with the pointer, encrypted like SSH recordings, and replays under
Sessions. Keys are left out: they would include passwords typed on the remote screen. No
recording, no session. A session ends when its recording reaches
`WARDX_DESKTOP_RECORDING_MAX_MB` (256), because a replay is read into memory.

## Settings

| Setting | Default | |
|---|---|---|
| `WARDX_GUACD_HOST` | empty: off | Compose sets `guacd` |
| `WARDX_GUACD_PORT` | 4822 | |
| `WARDX_DESKTOP_PORT` | 8742 | Private: only the web server connects |
| `WARDX_DESKTOP_MAX_SESSIONS` | 15 | Per gateway |
| `WARDX_GUACD_MEMORY` | 1536m | Compose: the container's memory limit |

guacd is handed passwords in the clear: keep it on the private Compose network and never publish
its port.

## Tested

CI opens real desktops through a real guacd: xrdp (TLS) and FreeRDP's server with network level
authentication, with a wrong password and a wrong certificate too. **Not yet tried on a real
Windows machine.**

## Not there yet

VNC; the clipboard; signing in to one machine with an account stored on another (a domain
account works only on a target of its own); opening the desktop in an installed RDP client.
