# Companies (tenants) in one installation

One PAMX installation can serve several companies. Each has its own PostgreSQL database with
its own users, roles, directory, folders, vault, sessions and audit chain. Nothing is shared
between two companies' databases, so no query can mix them up.

## What lives where

| | Where |
|---|---|
| List of companies (`platform.tenants`) | main database |
| Every company's keys (`keystore.tenant_keys`), wrapped by the master key | main database |
| Users, vault, sessions, audit and everything else | the company's own database |
| Recordings | the shared store, encrypted with the company's `files` key |

The main database is itself the first company, `default`: the company that runs PAMX. An
installation that never adds another works as before, and upgrading changes nothing in it.
Users live in each company's own database (decided 2026-12-23; this replaces decision 1 in
`TENANCY_KEYS.md` §10, which had them in the parent database).

## How a request finds its company

`src/dependencies/tenant.py` decides, then `current_tenant()` answers for the rest of the request.

- Signing in: the company code on the form. Empty means the main company.
- After that: the `tid` claim of the signed token. A header cannot change it (403, audited).
- SSH gateway: `ssh -p 2222 acme/alice%root%core-sw-1@pamx`.
- Applications: the client id is `acme/<client id>`.
- Scheduler jobs run once in each active company; only the leader runs them, as before.
- `wardx --company acme <command>` for the CLI.

An unknown or suspended company gets the same answer as a wrong password.

## Who may do what

`tenants.manage` (add, rename, suspend) and `cluster.view` work only in the main company,
whatever a role says. The main company's administrators cannot open another company's data.

## Keys

A company's secrets are sealed with data keys wrapped by that company's own vault key, bound to
its id. The main company used to wrap its data keys with the master key directly; the re-wrap job
moves those to its own vault key (from 10 minutes after the start of a version that has it).
**From then on an older PAMX version cannot open those secrets**: to go back to one, restore a
database backup from before.

New versions (Setup → Encryption keys, `keys.manage`, administrators only; `042_key_rotation.sql`,
`src/services/keys/key_rotation_service.py`):

- **Vault key**: a new version is used at once. Every minute the leader moves secrets under
  older versions to it, 200 at a time. Only the wrapped data key changes, it is opened once
  before it is stored, and a secret that does not open is left alone and logged
  (`rewrap_failed`) without holding up the rest.
- **Recordings and audit keys**: new ones use the new version; older ones keep theirs.
- Older versions are never deleted: backups need them. A new version is not an answer to a
  leaked key (`TENANCY_KEYS.md` §6.1, not built).

**Replacing the master key**: put the new one in `WARDX_VAULT_KEK` and the old one in
`WARDX_VAULT_KEK_RETIRED` on every node, and restart. PAMX moves every company's keys to the new
one. When Encryption keys says "up to date" in every company, the old one can leave the
configuration; keep it offline as long as there are backups from its time
(`wardx backup decrypt` needs it).

## Operations

- PAMX's database user needs `CREATEDB` to add a company (`ALTER ROLE wardx CREATEDB;`). In the
  Docker setup it has it already.
- Migrations run in every company's database at startup. A company whose migration fails is
  switched off on that node and logged as `tenant_unavailable`; the others start.
- The base backup covers the whole server, so every company is in it. Restoring one company
  alone needs a dump of its database (`pamx_<code>`) and its keys from the main one.
- Suspending keeps all data. There is no delete yet: destroying a company's keys needs the
  two-person procedure in `TENANCY_KEYS.md` §7.
