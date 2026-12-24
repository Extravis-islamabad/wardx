# Sites and engines

A site is a network PAMX cannot reach by itself: a branch office, a cloud, a customer's network.
An engine in it leads the way (2026-12-24, `041_sites.sql`). This is Delinea's distributed engine,
built differently: nothing of PAMX is installed at the site.

## 1. How it works

- The engine is the OpenSSH client of any Linux machine in the site. It dials **out** to the
  gateway (port 2222), signs in with its own key and asks for `-R 1080`. The site's firewall needs
  no incoming port.
- PAMX opens connections into the site through that one: SOCKS requests, which ssh answers
  itself. Names are looked up in the site, so an address may be a name only known there.
- A target (or a discovery source for a network) has a site. Everything PAMX does with it then
  goes that way: SSH sessions, remote desktops, web sites, password changes and checks,
  dependencies, discovery, and reading host keys and certificates.
- Several engines in one site stand in for each other; the one that connected last is used.
- The same private address may exist in several sites; those are different targets.

Code: `src/transport/sites.py` (the way in, and "doors": local listeners that stand in for a
target), `src/gateway/engines.py` (signing in), `src/gateway/relay.py` (the way in for the API and
the scheduler), `src/rotation/drivers/sited.py` (every driver), `site_service.py`.

## 2. What an engine can and cannot do

- It gets no shell, no session and no forwarding on the gateway, and is no PAMX user.
- Passwords travel inside SSH or TLS that ends at PAMX, and the host keys and certificates pinned
  there are checked there. An engine sees which systems are contacted, not what is said.
  Exception: Telnet and other cleartext protocols are readable in the site, as they always are.
- Removing an engine, or switching its site off, ends its connection within seconds.
- Its machine can limit where PAMX gets to: add `-o PermitRemoteOpen="10.1.0.5:22 10.1.0.6:3389"`
  to the ssh command (OpenSSH 8.5 and later).

## 3. Setting one up

Setup → Sites → New site → Add engine. The console shows the two blocks of commands: one that
makes the key on the machine, and, once the public key is registered, one that installs a systemd
service. It checks the gateway's host key and dials in again whenever the connection ends.

- `WARDX_GATEWAY_PUBLIC_HOST` and `WARDX_GATEWAY_PORT` have to be the address engines reach.
- On Windows, the same ssh command works with the built-in OpenSSH client, started by a scheduled
  task; the console does not write that for you, and it is not tested.

## 4. When it is down

Sessions fail with "no engine of its site is connected", and password changes are tried again
later like for any unreachable system. After three minutes without an engine there is an alert
(`site.offline`), taken back when one returns. A gateway restart (every deployment) cuts the
engines off for some seconds.

## 5. Limits

- One gateway node holds an engine's connection. The API, the scheduler and the other gateways ask
  every node in `WARDX_RELAY_HOST` for it, so an engine may dial in to any of them
  (`docs/HIGH_AVAILABILITY.md`). Between servers port 8743 is for them alone: who listens there
  sees which systems are contacted.
- ssh reports a connection as open before it is: a closed port looks like a connection that ends
  at once, and discovery only lists services that answer.
- A web site's extra hosts go through the site when named in full; `*.example.com` does not.
- The directory for signing in to PAMX (LDAP) and web addresses in event rules are not reached
  through sites.

Tests: `tests/integration/rotation/test_sites.py` and one in `test_desktop.py`, with a real
OpenSSH client as the engine.
