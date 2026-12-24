# Automatic deployment

A push to `wardx_rashid` reaches the server by itself once its tests pass:

1. GitHub runs the tests (`.github/workflows/ci.yml`). If all pass, it moves the marker
   `refs/deploy/ready` to that commit.
2. Every minute the server looks at that marker (`pamx-autodeploy.timer`). For a new version
   it backs up every database, builds, starts it and waits until it is healthy.
3. If the build fails, the running version is not touched. If the new version does not start,
   the previous one is started again. That version is not tried again; push a fix.

The server only ever asks GitHub; GitHub has no access to the server, and no password or key
is stored anywhere for this. A GitHub self-hosted runner is deliberately not used: the
repository is public, and a pull request from a stranger could then run code on the server.

**Whoever can push to `wardx_rashid` can run code as root on the server.** Keep that list short.

## Install (once)

Copy `scripts/autodeploy` to the server, then `sudo bash install.sh`. The script is copied to
`/usr/local/sbin/pamx-autodeploy`; a later change to it needs `install.sh` again.

## Day-2

```bash
cat /var/lib/pamx-autodeploy/history            # what was deployed, and what failed and why
journalctl -u pamx-autodeploy -n 100            # full output
sudo systemctl disable --now pamx-autodeploy.timer   # stop automatic deployment
sudo rm /var/lib/pamx-autodeploy/failed         # try the failed version once more
```

- A new backend version restarts the gateway, which ends open SSH sessions.
- Backups are in `/home/PAM/backups/auto-*`, the last five. They are on the same disk and do
  not include `.env`: keep `WARDX_VAULT_KEK` offline, or a backup cannot be read.
- With several servers, let all but the first wait: `docs/HIGH_AVAILABILITY.md`, section 6.
- A failed start never restores a database by itself.
- If the repository becomes private, give root a read-only deploy key and set `PAMX_REMOTE` to
  the SSH address with `systemctl edit pamx-autodeploy`.
