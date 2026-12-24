# Discovery (2026-12-24)

Finds systems and accounts PAMX does not manage yet, and brings them in. Console: Setup →
Discovery. Permission: `inventory.manage`. Tables: schema `discovery` (`034_discovery.sql`).

## Sources

| Kind | What PAMX does | What it finds |
|---|---|---|
| Systems on a network | A TCP connection per address and port, and on SSH the greeting the server sends by itself. Nothing is sent and no login is tried. | Systems, with a platform guessed from the port and greeting |
| Accounts on a system | Logs in with a stored account, on that account's own target, and reads the list of accounts | Linux: accounts with a login shell. PostgreSQL: roles that may log in. MySQL and MariaDB: users. SQL Server: enabled logins. Windows: enabled local accounts, over OpenSSH. Active Directory: enabled domain accounts and joined computers. Network devices: the local users in the configuration of Cisco IOS and NX-OS, Junos, FortiOS, PAN-OS, VRP and Comware, and of RouterOS over API-SSL. Other systems: what their password changer lists (ROTATION.md §19) |

- **Clouds:** a target with the platform Amazon Web Services or Google Cloud, and an account with a
  key for it. PAMX asks the provider's own API; it only reads, and never changes the key.
  - AWS: an access key (id and secret) with the managed policy `SecurityAudit`. Finds IAM users
    and, in every enabled region, EC2 computers by their private address. Privileged: the policy
    AdministratorAccess or IAMFullAccess, directly or through a group; own policies that amount
    to the same are not recognised.
  - Google Cloud: a service account's key file with the roles Viewer and Security Reviewer. Finds
    the project's service accounts, the people its access policy names (not members of groups, nor
    access given on a folder or the organisation), and computers. Privileged: owner, editor and
    those who may give access.
  - The target's site is where the computers found are. Anything the key may not read fails the
    whole scan and says what is missing.
- A source scans at most 2048 addresses, never loopback, link-local or multicast ones.
- An account scan follows the rules of rotation: the target's SSH host key or certificate has
  to be pinned first. It only reads, so `WARDX_ROTATION_ENABLED` and the target's rotation
  switch do not apply.
- A refused password stops the schedule until someone scans by hand, so that repeated scans
  never lock an account.
- "Privileged" means: root or a member of `sudo`, `wheel` or `admin`; a superuser or a role that
  may create roles; a MySQL user with SUPER; a domain account that Active Directory protects as
  an administrator (`adminCount`); on a network device, the full administrator role (privilege 15,
  network-admin, super-user, super_admin, superuser, level 3 and up, the group full).
- A Cisco IOS login below privilege 15 uses its stored enable password.
- Users that only sign in to the network (802.1X, PPP) are left out on Huawei.
- Network devices, SQL Server and written lists were tested on simulated systems only, and so were
  the clouds.

The scheduler starts due sources every 20 seconds, so "Scan now" can take that long to begin.

## Whose rights

A scan works with the rights of whoever saved the source last, and a rule's import with those
of whoever saved the rule last, both checked when it happens. When that person is disabled or
loses the right, it stops and says so. Logging in with an account needs "manage accounts" on its
folder, and so does importing into a folder.

## Findings and rules

- A finding is new, in PAMX, or ignored. Ignored stays ignored; something removed from PAMX is
  new again at the next scan.
- After a scan, the first rule that fits a new finding decides: import it, or ignore it.
- An imported system is a target without a pinned key and with rotation off.
- An imported account has no password. Where the importer may manage the source's login account,
  that account becomes its reconcile account, so "Reconcile" can set a password PAMX knows.
- Systems are compared by address and port. A target saved by name and found by IP address is
  shown as new; ignore it.

Not covered yet: Azure. Services and scheduled tasks that use an account are found from the
account itself (ROTATION.md §18).

Tests: `tests/integration/rotation/test_discovery.py`; the real MySQL, MariaDB and Samba servers
in GitHub's tests list their accounts too.
