# The master key in an HSM

The master key locks every company's own keys, and those lock the secrets, recordings and audit
chain. It is either in the configuration (`WARDX_VAULT_KEK`) or in a hardware security module,
which never gives it out: PAMX hands the HSM a company's key and gets it back locked or unlocked.

Any HSM with a PKCS#11 library for Linux (x86-64, glibc) that does AES-256-GCM should work.
**Tested on SoftHSM2 only**, on every push; try yours with `hsm check` first. Not supported: HSMs that insist
on choosing the GCM nonce themselves, as some do in their FIPS mode. The check fails on those.

| Setting | |
|---|---|
| `WARDX_MASTER_KEY` | `file` (default) or `hsm`: which one locks new things |
| `WARDX_HSM_MODULE` | the vendor's library, as the container sees it |
| `WARDX_HSM_TOKEN` | label of the token (partition) |
| `WARDX_HSM_KEY` | label of the key, at most 60 characters |
| `WARDX_HSM_PIN_FILE` or `WARDX_HSM_PIN` | the user PIN; a file, readable by user 10001, is better |

The API, the scheduler and the gateway on every server need the same settings and a way to the HSM.

## Moving the key into the HSM

1. Give the containers the library, its configuration and the PIN, in `docker-compose.override.yml`
   (Git ignores it, and Compose reads it by itself):

   ```yaml
   services:
     api: &hsm
       volumes: ["./hsm:/hsm:ro"]
     gateway: *hsm
   ```

   Many libraries also want an environment variable that names their configuration; it can go in
   `.env`.
2. In `.env`, set the four `WARDX_HSM_*` values. Leave `WARDX_MASTER_KEY=file` for now.
3. Make the key and try it. Neither touches the database:

   ```bash
   docker compose run --rm --no-deps api python -m src.cli hsm create-key
   docker compose run --rm --no-deps api python -m src.cli hsm check
   ```

   With a key made by the HSM's own tools (a key ceremony), only run `hsm check`. It must be an AES-256
   key that may encrypt and decrypt, and may not be extracted.
4. **Back up the HSM** (its cluster or the vendor's backup). Without the key every secret is lost.
5. Set `WARDX_MASTER_KEY=hsm`, keep `WARDX_VAULT_KEK`, and run `docker compose up -d` on every
   server. Open sessions end. With several servers, give all of them the HSM's settings (step 2) and
   restart before switching the first one.
6. PAMX moves everything within minutes. When **Encryption keys** no longer says "master key being
   replaced", in any company, empty `WARDX_VAULT_KEK` and restart.

**Keep the old key offline.** Database backups and encrypted archives from before the move still
need it. To open one, put the key in `WARDX_VAULT_KEK_RETIRED`.

Going back is the same with `WARDX_MASTER_KEY=file`. A new key in the HSM: make one with another
label and change `WARDX_HSM_KEY`; the old one stays in the HSM for what is still under it.

## When the HSM is away

- What is running goes on: opened company keys stay in memory. A key not used since the start, a new
  company and a new key version have to wait.
- A server that starts without the HSM refuses to start, as with a wrong key.
- `/health/ready` still answers 200, so a load balancer keeps the server, and says "master key
  unreachable". The log says `master_key_unreachable`, and Encryption keys shows the reason.
- A lost connection is renewed by itself. A **refused PIN is not tried again** until a restart,
  because HSMs lock themselves after a few. Containers restart by themselves, so stop them if the
  PIN is wrong.

What an HSM does not do: opened company keys are in the memory of PAMX, so someone with full control
of a running server can still read secrets. It does mean that a stolen database, backup or `.env`
opens nothing without the HSM.
