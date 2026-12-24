# Watching sessions, and messages into them

**Activity → Sessions → Watch**, for sessions that run now: SSH, remote desktops (in the browser or
an RDP client) and web sites. Tables: `access.session_watches`, `access.session_messages`
(`054_live_sessions.sql`).

| | Permission |
|---|---|
| Watch | `sessions.view_all` (administrators, auditors) |
| Send a message, disconnect | `sessions.terminate` (administrators) |

## Watching

The gateway stores the recording in encrypted pieces while the session runs. Watching reads those
pieces through the API, so it needs no way to the gateway and works whichever node holds the
session, as long as the API and the gateway use the same recording store (as replays do).

- The picture is a few seconds behind. Normally a piece is stored every
  `WARDX_RECORDING_FLUSH_SECONDS` (5), and every second while someone watches.
- It starts from the beginning of the session and catches up; a long desktop session takes a while.
- Watching only: nothing can be typed or clicked.
- Each watch is on the audit trail as `session.watch`. Who has not looked for a minute begins a new
  one. The person in the session is told that it is recorded, not that someone watches now: check
  what the law and your works council ask for.
- If a piece did not reach the store, watching stops with a message. The replay is complete.

## Messages

One line of up to 500 characters, with the sender's name, shown within a few seconds:

- **SSH:** a red line in the terminal, with a bell. A full-screen program such as `vim` draws over it, and it
  does not disturb what was typed.
- **Browser:** a bar over the desktop until it is closed.
- **RDP client:** a strip over the picture for 15 seconds.

Not in sessions that run a single command (`ssh gateway 'command'`), whose output a program may be
reading. Messages are in the recording, and on the audit trail as `session.message` with their text.
