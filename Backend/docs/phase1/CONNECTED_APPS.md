# Connected apps and the browser extension

Built 2026-12-25. An app that uses PAMX in someone's name is connected once, in the console, and
gets tokens of its own. It never sees the password, and MFA and single sign-on work as always.

```
app ──opens──> console /connect ──"Connect"──> one-use code ──> app
app ──code + its secret (PKCE)──> POST /auth/apps/token ──> tokens
```

- **They reach little** (`src/core/app_scope.py`): the extension the vault list, check-outs and
  "My passwords"; the desktop client the vault list, check-outs and opening sessions. An
  administrator's extension cannot manage users.
- **They end alone**: Security, "Connected apps", Disconnect. Signing out of the console leaves them
  connected; a changed password or role, or a switched-off user, ends them all. Unused for
  `WARDX_JWT_REFRESH_DAYS`, they end by themselves; after single sign-on, when that sign-in ends.
- PAMX hands a code only to its own extension (`WARDX_EXTENSION_IDS`) or to a program on the same
  computer (127.0.0.1). A code works for a minute; a wrong secret ends it.
- Sign-in networks count for every call. Audited: `auth.app_connect`, `auth.app_disconnect`; what an
  app does is in the trail under the person's name.

## Browser extension

`Frontend/clients/browser-extension`, plain files, no build. The console offers it for download.

- **Only on a click** in its window (Ctrl + Shift + L). It has no access to pages otherwise.
- **Only on the account's own site**: the host in the target's address, exactly. A page at
  `mail.example.com.evil.net` gets nothing. An unencrypted page takes a second click.
- Filling in is a check-out like in the console: same rights, approval, audit. It stays "In my
  hands" until it is given back or ends.
- Its tokens are in memory only: after closing the browser, connect again (one click while signed in
  to the console).
- New passwords for a site go to "My passwords", typed or made up.

**To roll it out**: Chrome and Edge install an extension by company policy only from a store or an
update address of your own. The id in `manifest.json` comes from its `key`; published in a store it
may get another: then set `WARDX_EXTENSION_IDS`. Loaded unpacked, it works for trying out.

Not there yet: filling in by itself when a page opens; noticing a password typed by hand; one-time
codes; accounts by a web address in a template field; Safari.

Tested in CI with a real Chrome against a real PAMX. **Not yet tried: Edge and Firefox, and real
sites** (forms differ widely).

## Desktop client

`Frontend/clients/desktop-client`: `PAMX.exe`, for Windows 10 and 11. It needs only the .NET
Framework that is part of Windows. The web console's image builds it and offers it for download;
`build.ps1` builds it on any Windows, with the compiler inside Windows.

- **Desktops** open in tabs, in Windows' own Remote Desktop control, through the RDP port of the
  gateway ([RDP client](REMOTE_DESKTOP.md)). That port must be set up and reachable.
- **Terminals** open in a window of their own, with the ssh of Windows and a gateway password that
  works once. ssh asks the program for it: it is on no command line. The gateway's host key comes
  from PAMX (`GET /gateway/info`), so a false gateway is refused without asking the person.
- **Web sites** open in the browser.
- **Copy password** is a normal use of the credential; it leaves the clipboard after 30 seconds and
  stays out of the clipboard history. "Held by me" gives it back.
- It keeps the server's address on the computer, nothing else. Closing it ends the connection.

Not there yet: terminals in tabs; asking for access (it points to the console); macOS and Linux.

The program is **not signed**: Windows warns at the first start ("More info", "Run anyway"), and
some companies block it. That needs a code-signing certificate of your own.

Tested in CI on a real Windows against a real API and SSH gateway. **Not yet tried: a real Windows
desktop in a tab**; so far the control only reported a server it could not reach.
