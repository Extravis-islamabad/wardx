# PAMX on several servers

With two or more equal servers, one may fail or be restarted and people keep working. This guide
sets that up; `Backend/docs/phase1/HA_DR.md` says how it works inside, and
`Backend/docs/phase1/runbooks/failover.md` what to do when something fails.

```
  people, applications, engines of sites
                  │  443, 2222, 3390
        load balancer (two, one address)
            ┌─────┴─────┐
         pamx-1  ◀──▶  pamx-2        each: console, API, scheduler, gateway,
            └─────┬─────┘                  guacd, browser
        ┌─────────┴─────────┐
  PostgreSQL + standby   S3 store (recordings)
```

| What fails | What people notice |
|---|---|
| A PAMX server | Sessions on it end; signing in again to a session works at once on the other. The console goes on with the same sign-in. |
| The server that ran scheduled work | Nothing; another takes over within about 15 seconds. |
| The server a site's engine was connected to | The engine dials in again, to the other one, within seconds. |
| The database's primary | Errors until the standby is promoted (seconds with Patroni). |
| A load balancer | Nothing, when there are two with one address (keepalived, or the balancer's own way). |

## 1. What it takes

- **Two or more PAMX servers**, set up like a single one (`docs/DOCKER.md`), in one network.
- **PostgreSQL 16 or later with a standby.** Patroni, a managed service, or your database team's
  way; see the failover runbook, section 2. PAMX needs an account that may create databases (every
  company has its own) and connects to whichever server accepts writes.
- **An S3 store** for recordings, such as MinIO, Ceph or a cloud's. Recordings are encrypted
  before they get there.
- **A load balancer** that speaks the PROXY protocol: HAProxy (`deploy/ha/haproxy.cfg` is ready
  but for two addresses and the certificate), F5, NGINX Plus or a cloud's.

| From | To | Ports |
|---|---|---|
| People, applications, engines | Load balancer | 443, 2222, 3390 |
| Load balancer | PAMX servers | 3741, 2222, 3390 |
| PAMX servers | Each other | 8743: the way to sites whose engine is on the other. **Nobody else** |
| PAMX servers | Database, store | 5432, 9000 or 443 |

Close 3741, 2222 and 3390 on the PAMX servers for everyone but the load balancer, or people can
go around it.

## 2. The first server

```bash
sh scripts/docker-init-env.sh       # not if this server already ran PAMX: keep its .env
```

In `.env` set `POSTGRES_USER`, `POSTGRES_PASSWORD` and `POSTGRES_DB` to those of the shared
database, `WARDX_GATEWAY_PUBLIC_HOST` to the load balancer's name, `WARDX_CORS_ORIGINS` to the
console's address, and `WARDX_S3_ACCESS_KEY`, `WARDX_S3_SECRET_KEY`, `WARDX_S3_BUCKET`. Then:

```bash
sudo sh deploy/ha/prepare.sh --name pamx-1 --address 10.0.0.11 --others 10.0.0.12 \
  --db 10.0.0.31,10.0.0.32 --balancers 10.0.0.21,10.0.0.22 --s3 https://s3.example.com
docker compose up -d --build
```

`prepare.sh` writes the rest of `.env` and makes `ha-keys/`: the SSH host key and the certificate
for RDP clients that every server has to show alike.

## 3. The other servers

Copy `.env` and `ha-keys/` from the first server over SSH (they hold every key PAMX has), then run
`prepare.sh` with this server's own `--name`, `--address` and `--others`, and start it. With three
servers, `--others` lists the other two, separated by a comma; run it again on the first ones.

A server whose key-encryption key or host key differs refuses to start and says so in its log.

## 4. Moving a single server

1. Stop PAMX (`docker compose stop api gateway`) and back it up.
2. Copy every database to the shared server: `pg_dump -Fc` and `pg_restore -C` for `wardx` and
   each company's (`psql -l` lists them).
3. Copy `/data/recordings/store` of the `wardx-data` volume into the bucket, with the same paths:
   `mc mirror <mountpoint>/recordings/store store/pamx-recordings`.
4. Go on with section 2. `prepare.sh` keeps the host key people's SSH clients know.

The old database stays in the `pg-data` volume until you remove it.

## 5. Seeing that it works

- The console's overview shows every gateway, the scheduler that leads and the database's standby
  (`/api/v1/health/cluster`).
- The audit trail has to show people's own addresses. If it shows the load balancer's, it is
  missing in `--balancers`. If SSH and RDP do not connect at all through it, it is missing there
  too, or it does not send the PROXY header (HAProxy: `send-proxy-v2`).
- Stop one server (`docker compose stop`) and use PAMX. Do that before you depend on it.

## 6. New versions

Update one server after the other. With automatic deployment (`docs/AUTODEPLOY.md`) let every
server but the first wait, or all restart at once: `sudo systemctl edit pamx-autodeploy` and

```
[Service]
Environment=PAMX_DELAY_MINUTES=15
```

The first new version changes the database while the others still run the old one, so update them
the same day.

## What was tested

On every push, GitHub starts two servers with HAProxy as described here (`deploy/ha/test`), opens
sessions through both, reaches a site from both, and takes one away. The HA lab
(`lab/ha/README.md`), which someone has to start, also kills the database's primary. Not tested:
other load balancers, Patroni itself, and three or more servers.
