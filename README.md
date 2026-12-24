# PAMX — Privileged Access Management

Working name (trademark check pending). Stands alone, or plugs into MonetX.
Same stack as MonetX so engineers move between them freely.

| Part | Stack | Folder |
|---|---|---|
| API, vault, workers | FastAPI · async SQLAlchemy 2 · Pydantic v2 · PostgreSQL · raw SQL migrations · APScheduler | `Backend/` |
| Web console | React 18 · Vite · TypeScript strict · antd 6 · TanStack Query · RHF + zod · Tailwind | `Frontend/` |

## What works today (Phase 0 → start of Phase 1)

- **Identity:** local users, argon2id passwords, JWT access + refresh, lockout after 5 failures,
  sign-out-everywhere (token version), roles `admin` / `approver` / `auditor` / `user`.
- **MFA:** TOTP (RFC 6238, any authenticator app) for the console *and* the SSH gateway (second
  keyboard-interactive prompt). Seed encrypted in the vault, each code accepted once, 10 single-use
  recovery codes, wrong codes count towards lockout. `WARDX_MFA_REQUIRED_ROLES=["admin"]` forces
  enrolment: those users can only reach the Security page until MFA is on. Admins can reset a
  user's MFA (lost phone). The gateway drops a connection after 3 failed auth attempts.
- **Directory sign-in (LDAP / Active Directory):** configured in the console (Directory page, AD and
  OpenLDAP presets, "test a user" lookup). Search-then-bind with RFC 4515 filter escaping; empty
  passwords refused before any bind; ambiguous matches refused. Groups (AD `memberOf`, or a group
  search for OpenLDAP `groupOfNames`) map to PAMX roles, highest wins, refreshed every sign-in —
  removing someone from the group locks them out at their next sign-in. Users are created on first
  sign-in; local accounts always win a name clash. Lockout, MFA and audit apply; the service
  account's password is kept in the vault. Works for console and SSH gateway logins alike.
- **Directory sync** (scheduled, default hourly; Preview and Run now in the console): leavers and
  people removed from every mapped group are disabled at once — tokens revoked, check-outs revoked,
  live gateway sessions killed with the reason shown in their terminal. Role changes apply without
  a sign-in. Safety valve: a run that would disable more than N% (default 20) of directory users
  stops unchanged for review (apply with force); an unreachable directory changes nothing; a name
  matching several entries is reported, never disabled. Only sync-disabled users are re-enabled by
  sync; an admin's disable always stands.
- **Vault:** envelope encryption — AES-256-GCM per secret version with its own data key, wrapped by
  a key-encryption key (KEK). Owner + version bound as associated data, so a ciphertext moved to
  another account fails to open. KEK rotation via retired keys. The master key can be in an HSM
  (`Backend/docs/phase1/HSM.md`).
- **Inventory:** targets (Cisco, Huawei, H3C, Juniper, MikroTik, Fortinet, Palo Alto, Linux,
  Windows, databases) and privileged accounts with per-account policy: needs approval, exclusive,
  max minutes.
- **Access:** request → approve/deny (never your own) → check out → reveal (audited, no-store) →
  check in / admin revoke; exclusive check-out is race-safe (row lock); expiry sweeper closes
  overdue check-outs and stale requests.
- **Audit:** every action, success or failure, in a SHA-256 hash chain; table is append-only by
  trigger; `POST /audit/verify` pinpoints the first tampered event.
- **SSH session gateway** (`WARDX_APP_ROLE=gateway`): `ssh -p 2222 you%account%target@wardx`.
  Signs in with the PAMX password (same lockout), checks the account out for the session (or uses
  your approved request / existing check-out), injects the vaulted password or key — the user never
  sees it — and hands the account back on disconnect. Records every session (asciicast, SHA-256
  stored in the audit chain), logs each command *before* it runs, erases commands that match deny
  rules on the device before Enter reaches it, pins target host keys on first use and refuses to
  send the credential to a changed key, and lets an admin kill a live session from the console.
  SFTP, port and agent forwarding are off.
- **Console:** dashboard, accounts (check out / request / reveal with 30 s auto-hide / SSH connect
  hint), check-outs, approval queue, live sessions with replay and command log, command policy with
  a rule tester, targets with host-key status, audit with integrity check, users; dark and light themes.

## First-time setup (every clone)

```bash
sh scripts/dev-setup.sh
```

Installs the pinned, checksum-verified `gitleaks` into `~/.local/bin` and runs
`git config core.hooksPath .githooks`, so every commit is scanned for secrets before
it is made. The same scan runs over the full history on every push and pull request
(`.github/workflows/gitleaks.yml`). A deliberate test literal that trips the scanner
gets an inline `# gitleaks:allow` comment on that line only, never a file or rule ignore.

## Run it with Docker

```bash
sh scripts/docker-init-env.sh   # .env with generated secrets
docker compose up -d --build    # console on http://localhost:3741, gateway on :2222
```

See [docs/DOCKER.md](docs/DOCKER.md).

## Run it locally

```bash
# Backend (Python 3.11+)
cd Backend
uv venv --python 3.11 .venv && uv pip install --python .venv/bin/python -r requirements-dev.txt
cp .env.example .env                       # point WARDX_DATABASE_URL at an empty PostgreSQL 14+
.venv/bin/uvicorn main:app --port 8741     # runs migrations, creates the first admin
cat .wardx/initial-admin-password          # development only; set WARDX_BOOTSTRAP_ADMIN_PASSWORD otherwise

# Session gateway (second process, same .env)
WARDX_APP_ROLE=gateway .venv/bin/python main.py   # listens on :2222

# Frontend (Node 20+)
cd Frontend
npm install && npm run dev                 # http://localhost:3741, proxies /api to :8741
```

No PostgreSQL handy? `pip install pgserver` gives an embedded one; the integration tests use it
automatically.

## Tests

```bash
cd Backend && .venv/bin/python -m pytest -q   # unit + integration (embedded PostgreSQL)
cd Frontend && npm run build                  # tsc strict + vite build
```

### Gateway: known limits

- Commands are rebuilt from keystrokes. With deny rules active, keys the gateway cannot follow
  (arrows, history, Tab) are disabled; without rules they pass and the logged line is marked
  `edited`. Typed passwords at device prompts (e.g. `su`) are logged as commands.
- Recordings are files under `WARDX_RECORDING_DIR`; object storage (S3/MinIO, WORM) comes with HA.
- Rule changes apply to sessions that start after the change.

## Next (Phase 1 MVP, see the PAM Product Plan)

1. Telnet through the gateway; vendor-aware prompts for enable/privilege levels (Cisco, Huawei).
2. Password rotation drivers (network devices via Netmiko, Linux, Windows/AD) with verify + rollback.
3. Discovery (subnets, AD, MonetX device registry sync via `targets.external_ref`).
4. Duo Verified Push. (Security keys, RADIUS and Duo: `Backend/docs/phase1/SECOND_STEP.md`; single
   sign-on: `Backend/docs/phase1/SINGLE_SIGN_ON.md`.)
5. RDP gateway (guacd), break-glass. (SIEM: `Backend/docs/phase1/LOG_FORWARDING.md`.)
