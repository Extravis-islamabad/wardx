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

- The browser may send keys, pointer and window size, and what the folder allows of the
  clipboard and files (next section). Printing and sound are off in both directions.
- Kill, check-out expiry, a disabled user and a suspended company end the session within
  seconds, as with SSH.
- Command rules do not apply: a desktop has no command lines.

## Clipboard and files

Four switches per folder (folder, "Remote desktop"), all off at first and inherited like the
other policies: **paste**, **copy**, **upload**, **download**. Changing them needs
"manage_members" on the folder or `safes.manage`, is audited, and counts for sessions opened
afterwards.

- **Paste** sends the computer's text only when the person presses Ctrl + V (or uses the Transfer
  panel), never by itself. A copy made inside the desktop is not replaced by an older text.
- **Copy** hands over text copied in the desktop. Text only, up to 256 KB each way.
- **Files** go through a drive the desktop shows as "Files on PAMX", with a folder of its own per
  session, deleted when the session ends (and at gateway start, if something was left). Files
  can also be dropped onto the desktop.
- Each text and file is on record with its size, files also with name and SHA-256: in the audit
  trail (`session.paste`, `.copy`, `.upload`, `.download`) and under Sessions, "Transfers". The
  contents are kept nowhere, not even in the recording. If that record cannot be written, the
  session ends.
- Enforced twice for texts: the gateway drops what is not allowed (`src/gateway/transfers.py`),
  and guacd is told the same. Files never pass through guacd's own file transfer: the gateway
  reads and writes the drive (`src/gateway/file_transfers.py`), guacd only shows it to the target.
- The drive itself is attached when upload or download is allowed, and the target can read and
  write it either way: with only "upload", what the target writes there cannot be fetched.
- Files are not scanned for malware.
- A Linux target shows the drive only if its xrdp was built with FUSE. Ubuntu 24.04's is (under
  `~/thinclient_drives`), Ubuntu 26.04's is not; the clipboard works on both.

The gateway and guacd share the volume `desktop-files` at the same path and run as the same user
(10001). It belongs to one gateway: with several, each has its own guacd and its own volume.

## In your own RDP client

An account's menu, "Open in Remote Desktop app", downloads an `.rdp` file for mstsc or another
client. It opens one desktop, once, within two minutes, from the address it was downloaded at.

- The user name in the file is the ticket. The port asks for no password and looks at none:
  signing in, MFA and approvals stay in the console, and the vaulted password never reaches the
  person's computer. Forwarding the file is of little use, but treat it as a key until opened.
- The gateway is the RDP server (`src/gateway/rdp/`): it redraws what guacd shows. Recording,
  kill, limits, the certificate pin and the folder's clipboard rules are the same code as in the
  browser. A session that is refused or ended says why on the client's screen.
- Clipboard: texts, as each folder allows; fetched from the computer only on Ctrl + V or
  Shift + Insert. **Files, sound, printers and drives do not cross**: use the browser for files.
- The window keeps the size it was opened with. Keys go through as on a US keyboard, so the
  target's own keyboard layout decides, as in a direct connection.
- TLS only, without network level authentication (there is no password to prove). The certificate
  is self-signed, made on first start as `rdp_tls.pem` beside the SSH host key, so clients warn.
  `WARDX_RDP_CERT_FILE` (PEM, certificate and key) takes a trusted one. Windows also warns about
  the publisher of an unsigned file.
- Open `WARDX_RDP_PORT` (3390) in the firewall for users. The file names
  `WARDX_GATEWAY_PUBLIC_HOST`, or the console's own address while that is `localhost`.

## Recording

Everything drawn is recorded, with the pointer, encrypted like SSH recordings, and replays under
Sessions. No recording, no session. A session ends when its recording reaches
`WARDX_DESKTOP_RECORDING_MAX_MB` (256), because a replay is read into memory.

### Keys typed

Off at first: a folder's "Remote desktop" tab has "Record the keys typed" (`058_desktop_keys.sql`),
inherited like its other settings, for desktops and web sites, in the browser and in an RDP client.

- The keys go into the recording itself, so they are encrypted, checked, kept and deleted with it,
  and whoever may replay the session may read them; every replay is audited. In the replay they are
  listed as lines below the picture, with a search; a line leads to its moment.
- **Passwords typed on the remote screen are among them**: PAMX cannot tell a password box from
  another. The vaulted password is not: PAMX signs in with it itself. Text that is pasted is not
  either; "Transfers" has its size.
- The person is told at the start of the session. In many countries that is not enough for people
  who work there: ask whoever is responsible for data protection before turning it on.
- They are the keys as pressed: what an input method (Chinese, Japanese) made of them is not there.

## Settings

| Setting | Default | |
|---|---|---|
| `WARDX_GUACD_HOST` | empty: off | Compose sets `guacd` |
| `WARDX_GUACD_PORT` | 4822 | |
| `WARDX_DESKTOP_PORT` | 8742 | Private: only the web server connects |
| `WARDX_RDP_PORT` | 0: off | For people's RDP clients; Compose publishes it on 3390 |
| `WARDX_RDP_PUBLIC_PORT` | same | If users reach it on another port |
| `WARDX_RDP_CERT_FILE` | self-signed | PEM with certificate and key |
| `WARDX_DESKTOP_MAX_SESSIONS` | 15 | Per gateway |
| `WARDX_DESKTOP_FILES_DIR` | empty: no files | Compose sets `/transfers` |
| `WARDX_DESKTOP_FILE_MAX_MB` | 200 | One upload |
| `WARDX_DESKTOP_FILES_MAX_MB` | 1024 | A session's drive; beyond it the session ends |
| `WARDX_GUACD_MEMORY` | 1536m | Compose: the container's memory limit |

guacd is handed passwords in the clear: keep it on the private Compose network and never publish
its port.

## Tested

CI opens real desktops through a real guacd: xrdp (TLS) and FreeRDP's server with network level
authentication, with a wrong password and a wrong certificate too; clipboard and drive in both
directions on xrdp. Sessions to a real Windows server have worked; **clipboard and files have not
been tried on Windows yet.** The door for RDP clients is tested with FreeRDP's client, **not yet
with Microsoft's (mstsc)**.

## Not there yet

VNC; clipboard and files for web sessions; pictures and files on the clipboard; signing in to one
machine with an account stored on another (a domain account works only on a target of its own);
in an RDP client of one's own: files, sound and resizing the window.
