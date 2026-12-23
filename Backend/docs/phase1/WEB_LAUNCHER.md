# Web launcher (2026-12-24)

"Open session" on an account of an HTTPS target opens the site in a new tab, already signed in.
The site runs in a Chromium on the server; the user gets its picture and never the password.

```
browser ──WebSocket──> web (nginx) ──> gateway ──> guacd ──VNC──> browser service (Chromium) ──> site
```

The browser service is `Browser/` in this repository.

## Opening

1. Ticket, role, MFA, folder rights, approval, check-out and holds are exactly those of a remote
   desktop (REMOTE_DESKTOP.md).
2. The gateway looks at the site's certificate. One from a known authority, for that name, is fine.
   Any other is pinned on first use, and a different one later is refused until an administrator
   accepts it under Targets. Chromium is told to accept only that key.
3. A fresh Chromium opens the sign-in page, fills in the form and sends it. Nobody is watching
   yet: the picture is joined afterwards, and a password still in the form is wiped first.
4. Whether the form went away is written to the audit trail (`session.web_sign_in`). If it did
   not, the session still opens, so the user can read what the site says.

Found by themselves: a user name and password on one page, on two pages one after the other, in a
script-driven form, and HTTP authentication (the browser's own box). Where that fails, name the
fields under Targets (CSS selectors). A second factor is for the user to type.

## What the browser may do

- Reach the target's host and port, and the other hosts listed on the target (port 443), through a
  proxy of its own. Everything else is blocked, as are cleartext HTTP, this machine itself and
  link-local addresses.
- No downloads, uploads, printing, clipboard, developer tools, extensions or saved passwords.
- Each session has its own profile, screen and password; all of it is deleted at the end.

The container has no capabilities, a read-only disk and a memory limit, and shares a network with
the gateway and guacd only.

## Recording

As for remote desktops: the picture and the pointer, encrypted; not the keys.

## Settings

| Setting | Default | |
|---|---|---|
| `WARDX_BROWSER_HOST` | empty: off | Compose sets `browser`. Needs guacd too |
| `WARDX_BROWSER_PORT` | 4823 | |
| `WARDX_BROWSER_SESSIONS` | 4 | Compose: sites open at a time |
| `WARDX_BROWSER_MEMORY` | 1536m | Compose |

Chromium's sandbox needs user namespaces. Ubuntu 22.04 allows them. Ubuntu 24.04 forbids them to
unprivileged programs: set `kernel.apparmor_restrict_unprivileged_userns=0` there.

Chromium is as old as the image. Rebuild it about once a month:
`docker compose build --pull --no-cache browser && docker compose up -d browser`.

## Tested

CI signs in to a test site through the real service and a real guacd in each of the ways above,
with a wrong password, another certificate, a kill, and the browser closed from inside. **Not yet
tried on a real product's console** (firewall, hypervisor, cloud).

## Not there yet

A target has one protocol, so a device reached over both SSH and its web page needs two targets.
Sites that ask for a CAPTCHA, sign in with a certificate, or keep the form inside a frame from
another host are not signed in to automatically.
