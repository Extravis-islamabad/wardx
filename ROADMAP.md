# PAMX roadmap

Scope (changed 2026-12-23): feature and functionality parity with **Delinea Secret Server**,
built as one product on the MonetX architecture, sellable standalone or integrated with MonetX.
PAMX keeps its own look: its own colours, wording and layout, clearly not a copy of Delinea's
screens. Before this the target was the CyberArk feature set; the phases below still hold what
was planned then.

## Delinea parity

| Delinea capability | PAMX | Status |
|---|---|---|
| Nested folders with inherited permissions | Folders (safes with a parent, `027_folders.sql`) | ✅ |
| Favorites, Recent, Most Used, Checked Out | Starred, Recently opened, Opened most, In my hands | ✅ |
| Area navigation with folder tree | Icon menu with names, the pages of an area as tabs, one search box, folders beside the vault; everyday names (`Backend/docs/phase1/NAMES.md`) | ✅ |
| Check-out, access requests, multi-level approval | Check-outs, Approvals | ✅ |
| Secret templates with custom fields | Templates: text, notes, web address, number and choice fields; secret ones sealed and shown only on a check-out (`031_secret_templates.sql`). Every account still needs a target | ✅ |
| Files on secrets | An account keeps up to 20 files, sealed in the vault, read with a check-out (`057_account_files.sql`, `Backend/docs/phase1/FILES.md`) | ✅ |
| Personal folders | "My passwords" in the vault: one folder per person, for passwords only they use (`039_personal_folders.sql`, `Backend/docs/phase1/SAFES_AND_APPROVALS.md`) | ✅ |
| Secret policy inherited down folders | Approval, rotation and application access (`030_folder_policy_inheritance.sql`) | ✅ |
| Custom roles | Roles built from a permission catalog, never above the grantor's own (`029_custom_roles.sql`); directory groups can give them too | ✅ |
| IP address restrictions | Sign-in networks: roles, custom roles or people limited to addresses, on the console, the API and the SSH gateway (`032_sign_in_networks.sql`); `wardx networks clear` on the server is the way back in | ✅ |
| Heartbeat and remote password changing | Verify and rotation: Linux, local Windows accounts (over OpenSSH), MikroTik, PostgreSQL, MySQL, MariaDB, SQL Server, Oracle, VMware ESXi and vCenter, SAP, IBM z/OS and Active Directory; Cisco IOS/IOS-XE and NX-OS, Huawei VRP, H3C Comware, Juniper Junos, Fortinet FortiOS and Palo Alto PAN-OS (these, SQL Server, Oracle, ESXi, vCenter, SAP and z/OS tested on simulators only); for any other system over SSH, a password changer the administrator writes, with eight to start from (`043_password_changers.sql`, `Backend/docs/phase1/ROTATION.md` §19); AWS access keys, Google Cloud keys, and secrets of applications and passwords of people in Azure (Entra ID), on stand-ins only (`Backend/docs/phase1/CLOUD_KEYS.md`); no vCenter yet | 🟡 |
| Dependency changers | Windows services, scheduled tasks and IIS application pools get the new password of the local or domain account they run as (`040_account_dependencies.sql`, `Backend/docs/phase1/ROTATION.md` §18) | ✅ |
| SSH key rotation | Linux and Unix: the new key is proven before the old one is removed; also through a reconcile account (`Backend/docs/phase1/SSH_KEY_ROTATION.md`) | ✅ |
| Launchers: SSH, RDP, web | SSH gateway with recording and command rules; remote desktops in the browser, recorded, with clipboard and files where the folder allows them (`035_desktop_sessions.sql`, `046_desktop_transfers.sql`, `Backend/docs/phase1/REMOTE_DESKTOP.md`), also in an RDP client of one's own (tested with FreeRDP, not yet with mstsc); clipboard and files not yet tried on real Windows; web sites opened already signed in, in a browser on the server (`038_web_launcher.sql`, `Backend/docs/phase1/WEB_LAUNCHER.md`) | ✅ |
| Browser extension (Web Password Filler) | For Chrome, Edge and Firefox: fills in, saves and gives back passwords, on exactly the account's site; connected in the console, with tokens that reach little (`059_connected_apps.sql`, `Backend/docs/phase1/CONNECTED_APPS.md`) | ✅ |
| Desktop client (Connection Manager) | For Windows, one small program with nothing to install: the vault list, desktops in tabs, terminals, passwords for 30 seconds (`Frontend/clients/desktop-client`, `Backend/docs/phase1/CONNECTED_APPS.md`) | ✅ |
| Mobile app | The console installs on phones as an app, with notifications for approvals (`060_push.sql`, `Backend/docs/phase1/MOBILE.md`); no app stores | ✅ |
| QuantumLock (DoubleLock) | Extra locks: a credential opens only with the lock password of one of its people, not for administrators, PAMX itself, applications or emergency access; ML-KEM-1024 key pairs (`061_extra_locks.sql`, `Backend/docs/phase1/EXTRA_LOCKS.md`) | ✅ |
| FIPS mode | The backend image can be built to use only OpenSSL's FIPS 140-3 validated module (CMVP #5586); not nginx, PostgreSQL, guacd or the browser (`Backend/docs/phase1/FIPS.md`) | ✅ |
| Keystroke recording | A folder can have the keys typed into its desktops and web sites kept in the recording, readable and searchable next to the replay; off at first (`058_desktop_keys.sql`, `Backend/docs/phase1/REMOTE_DESKTOP.md`) | ✅ |
| Discovery, import rules | Setup → Discovery: network scans, accounts on Linux, Windows, PostgreSQL, MySQL, MariaDB, SQL Server, network devices and Active Directory (with its computers), and on any system whose written password changer lists them; users and computers in AWS and Google Cloud, people and applications in Azure (tested on stand-ins only); schedules, import and ignore rules (`034_discovery.sql`, `Backend/docs/phase1/DISCOVERY.md`) | ✅ |
| Reports, schedules, user audit report | Every action, view and refusal in the audit trail, with filters and CSV export; four reports made daily, weekly or monthly, as CSV (`036_report_schedules.sql`, `Backend/docs/phase1/REPORTS.md`) | ✅ |
| Event subscriptions, pipelines, inbox rules | Notifications and alerts; event rules that tell people, call a web address or change the password (`037_event_rules.sql`, `Backend/docs/phase1/EVENT_RULES.md`); notifications by e-mail (`053_mail.sql`, `Backend/docs/phase1/MAIL.md`) | ✅ |
| Distributed engine, sites | Setup → Sites: networks PAMX is not on, reached through an engine there that is only an OpenSSH client dialling out; sessions, desktops, web sites, password changes and discovery (`041_sites.sql`, `Backend/docs/phase1/SITES.md`) | ✅ |

Status: ✅ built · 🟡 partial · ⬜ not started · ⏸ deferred

## Release plan

| Release | Phases | Contents |
|---|---|---|
| **MVP: first sellable release** | **0–3** | Foundation and tenancy, vault and rotation (CPM), MonetX credential provider, session manager (PSM), discovery and JIT |
| Later | 4–8 | Secrets management, threat analytics, cloud and vendor access and certificates, endpoint agents, workforce identity and IGA |

Gate before Phase 1 starts: the security test suite (route permission coverage, crypto
round-trip and tamper, audit append-only) is in CI and green. ✅ met 2026-10-28, except
cross-tenant isolation, met on 2026-12-24 (below).

## Phase 0: Foundation and re-architecture (MVP, in progress)

| Item | Status |
|---|---|
| Vault: AES-256-GCM envelope encryption, KEK keyring and rotation, owner-bound AAD | ✅ |
| Identity: local users, argon2id, JWT, lockout, TOTP MFA, LDAP/AD sign-in, directory sync | ✅ |
| Access: request → approve (never your own) → check-out → reveal → check-in, expiry | ✅ |
| SSH session gateway: injection, deny rules, recording, kill, host-key pinning | ✅ |
| Hash-chained append-only audit with verification; keyed (HMAC) since the tenancy seams | ✅ |
| Re-layer backend and frontend onto exact MonetX layering | ✅ |
| Permission codenames instead of role checks | ✅ |
| Tenant key management design (`Backend/TENANCY_KEYS.md`, revision 3, decisions in §10) | ✅ approved |
| Companies (tenants): a database each, keys in the main one, company sign-in, gateway, scheduler and CLI, console page (`Backend/TENANCY.md`) | ✅ |
| Encryption key versions: Setup → Encryption keys; secrets move to the new vault key by themselves, and to a new master key (`042_key_rotation.sql`, `Backend/TENANCY.md`) | ✅ |
| Tenancy core, what is left: master key in an HSM (PKCS#11, tested on SoftHSM2; `Backend/docs/phase1/HSM.md`) | ✅ |
| Tenancy hardening (Part B): audit sink and checkpoints, backup/restore, ceremony tooling, TPM provider, cloud KMS, compromise tooling | ⏸ |
| Tenancy seams so Phase 1 needs no rewrite: key-provider interface (file provider only), keyed HMAC audit chain, single default-tenant context | ✅ |
| MonetX envelope and pagination shape; MonetX integration contract (SSO, device sync, credential provider for NCM) | ⬜ |

> **Tenancy built (2026-12-24).** `Backend/TENANCY.md` says how it works; Part B and the row
> above are still to do. The gate, `tests/security/test_cross_tenant.py` with none skipped, passes.

## Phase 1: Digital Vault and Central Policy Manager (MVP)

### Phase 1 plan (2026-10-28)

Built one module at a time, in this order. Each module ships backend, frontend and tests on the
targets/accounts template (`Backend/ARCHITECTURE.md`), in small commits with tests and the
frontend build passing at every commit. Effort is engineer-days.

| # | Module | Scope | Effort |
|---|---|---|---|
| 0 | Tenancy seams | Key-provider interface (file provider), keyed HMAC audit chain, default-tenant context | 2–3 |
| a | Safes | Safes, members, per-safe permissions on top of the codenames; accounts move into safes; existing accounts kept in a default safe | 5–7 |
| b | Approval workflow | Approval policies per safe: dual control, multi-level approver chains, ticket number field (validated against SupportX later) | 5–7 |
| c | Rotation engine and platforms | Spec `Backend/docs/phase1/ROTATION.md`. Core and recovery first, then Linux, MikroTik, Windows, Cisco, Huawei (Cisco and Huawei lab-unverified until a lab device is confirmed); verify and reconcile; Telnet-only devices non-rotatable; Windows refuses accounts with dependent services, tasks or app pools | 17–20 |
| c+ | Active Directory platform | Domain accounts over LDAPS: domain password policy, replication delay, verify; immediately after (c) | tbd |
| d | MonetX credential provider API | App identities and authentication, credential fetch at poll time, full audit trail, API document for the MonetX team | 5–7 |
| e | HA/DR | Active/passive API and gateway, DB replication guidance, vault behaviour on failover, DR runbook | 5–8 |

Review points: after (a) and (b).

Note for (c): when an emergency check-out overlaps a normal one, rotate-after-use must wait until
every holder (normal and emergency) has released the account.

- **Safes:** containers of accounts with per-safe members and permissions (list, use, retrieve,
  manage, approve).
- **Approvals:** dual control and multi-level approval chains, plus a ticket number checked
  against ITSM.
- **Rotation engine:** on a schedule, after check-in (exclusive check-out with forced rotation),
  or on demand. Verify and reconcile out-of-sync passwords. Complexity and age policies per
  platform.
- **Platform drivers:** Linux/Unix (SSH, passwd/chpasswd, SSH keys), Windows (WinRM/SMB), AD
  (LDAPS), Cisco IOS/NX-OS, Juniper, Fortinet, Palo Alto, Huawei, H3C, MikroTik, Oracle,
  MSSQL, PostgreSQL, MySQL, DB2, VMware ESXi/vCenter, AWS/Azure/GCP console users. A plugin
  SDK covers anything with a CLI or web login (the TPC/PMTerminal equivalent).
- **Dependent usages:** Windows services, scheduled tasks, IIS app pools and config files
  updated on rotation.
- **MonetX credential provider API:** MonetX fetches device credentials (SSH, SNMP v2c
  community and v3 auth/priv, API tokens) from PAMX at poll time instead of storing them.
  - App authentication: each MonetX instance or collector gets its own app identity (mTLS
    client certificate or a signed short-lived token), bound to a tenant and limited to the
    safes and targets it is allowed to read. No user accounts are used.
  - Every fetch is audited: app identity, target, account, purpose (poll, NCM backup,
    onboarding) and outcome.
  - Short client-side cache with TTL, so a PAMX outage doesn't stop polling at once. Values
    are never written to MonetX's database.
  - Rotation is coordinated: MonetX picks up the new credential on its next fetch.
- **High availability:** active/passive vault, a DR replica, distributed vaults for
  multi-site, cloud KMS behind `KeyProvider`.

## Hardening backlog (required before the first customer deployment)

Agreed on 2026-10-29. Not needed before the next module; all of it must ship before PAMX is
deployed for a customer.

| Item | What | Notes |
|---|---|---|
| Certificate expiry | Alert 30 days and 7 days before any pinned certificate (API-SSL or LDAP) expires, high severity on expiry; a re-pin path through the same read-and-accept flow | Document certificate renewal in `ONBOARDING_MIKROTIK.md` |
| Empty-password attempt budget | Confirm the wrong-password check still runs on every successful verify; document the "stored password refused, then empty tried" budget (two failed logins at most) | `ROTATION.md` |
| LDAP CA trust | Replace `verify_tls` off with "trust this CA certificate": the admin uploads a PEM, shown with its fingerprint, audited. Turning verification off only in development builds, never production, with a red banner whenever it is off; existing dev settings keep working | |
| Rotation docs split | Turn `ROTATION.md` into `docs/phase1/rotation/`: overview and safety rules, core engine and recovery, one file per platform, decisions and findings. All content kept | |
| Refused-request audit aggregation | Per application identity, audit the first refused request in full, then one summary event per minute with the count (and the error codes seen), so a flood of refusals can't flood the audit trail | Credential provider (module d) |
| SSH key passphrases | Store and serve a passphrase with SSH private-key credentials (vault, provider responses, console form) | Credential provider (module d) |
| Gateway host keys | No pinning on first use: a target without an accepted key opens no gateway session ("Host key not accepted", with a link to the Host key dialog for users with rights). One shared pin per target for rotation and the gateway. Existing first-use pins kept but flagged "pinned by first use, not reviewed" with a dashboard item until re-confirmed. Bulk "read host keys" for selected targets with per-row accept (fingerprint must still match). Tests: no session without an accepted key; legacy pin flagged; bulk accept refuses a changed row | Applies to the TLS certificate pin too |

## Phase 2: Privileged Session Manager (MVP)

- **Protocols:** RDP, VNC and web apps through a guacd-based HTML5 gateway (clientless), and
  database proxies (PostgreSQL, MySQL, MSSQL, Oracle).
- **Recording:** full video for RDP and GUI sessions, keystroke and command logs for SSH, a
  searchable index of commands and window titles.
- **Live control:** watching live sessions, messages into them (✅ today,
  `Backend/docs/phase1/LIVE_SESSIONS.md`) and terminate (✅ today); suspend and resume.
- **Native clients:** SSH with your own client (✅ today), and RDP with your own client via an
  RDP proxy (✅ today).
- **Command policy:** allow and deny lists (✅ deny today), per platform, safe and role.

## Phase 3: Discovery, onboarding, JIT and Zero Standing Privilege (MVP)

- **Discovery scans:** AD, Windows, Unix, network devices and clouds, for privileged and local
  admin accounts, SSH keys, service accounts and their dependencies.
- **Onboarding:** rule-based automatic onboarding into safes. MonetX device sync
  (`targets.external_ref`).
- **JIT:** time-boxed group membership, with temporary elevation to admin groups.
- **ZSP:** ephemeral SSH certificates and short-lived DB and K8s credentials, with no
  persistent accounts.

## Phase 4: Secrets management (machine identities) (later)

- **Secrets Manager:** a Conjur-style policy-as-code API for apps, CI/CD, containers and
  Kubernetes. Workloads authenticate by identity attributes (K8s service account, AWS IAM role,
  Azure MI, GCP SA, GitHub OIDC).
- **Credential providers:** CP and CCP equivalents, so apps fetch credentials at runtime with
  no hard-coded passwords. SDKs for Python, Java, .NET and Go.
- **Secrets Hub:** governs AWS Secrets Manager, Azure Key Vault and GCP Secret Manager.
- **Integrations:** Jenkins, Ansible, Terraform, Kubernetes (CSI and injector), OpenShift,
  GitHub Actions, Spring.

## Phase 5: Privileged Threat Analytics (later)

- **Behavioural baselining** per privileged user: time, source, target and command patterns.
- **AD attack detection** from DC event logs and traffic: Pass-the-Hash, Golden Ticket,
  Kerberoasting, suspicious DCSync, credential theft.
- **Bypass detection:** unmanaged privileged access that skips the vault (sign-ins to managed
  accounts with no check-out).
- **Risk scoring** per session, with automatic responses: rotate the credential, suspend the
  session, require re-approval.

## Phase 6: Cloud privilege, vendor access and certificates (later)

- **Cloud privilege:** JIT role elevation in AWS, Azure and GCP consoles and CLIs.
- **CIEM:** finds excessive cloud permissions and recommends right-sizing.
- **ZSP for clouds:** cloud VMs, Kubernetes and databases with ephemeral certificates.
- **Vendor privileged access:** VPN-less, agentless portal and time-bound invitations, with
  mobile-app biometric MFA, full recording, and no vendor accounts stored in AD.
- **Machine identity and certificates:**
  - Discovery and inventory of TLS certificates and keys.
  - Issuance, renewal and revocation across CAs (ACME, MS CA, public CAs).
  - Code-signing protection.
  - Readiness for short-lived certificates.

## Phase 7: Endpoint Privilege Manager (native agents) (later)

> **Evaluate first:** reuse AgentX components (agent runtime, enrolment, update channel,
> transport) before building a new endpoint agent. Decide build vs reuse before this phase starts.

- **Agents** for Windows, Linux and macOS, managed from PAMX policies.
- **Local admin removal** and least privilege. Application control (allow, deny, restrict) and
  controlled elevation of specific apps. JIT elevation requests with justification.
- **Credential theft protection:** LSASS, browsers and the credential store.
- **Ransomware protection:** blocks unknown processes from encrypting files.
- **Offline devices:** offline-capable policy for loosely connected devices.
- **Account onboarding:** discovered local admin accounts are onboarded automatically.

## Phase 8: Workforce and customer identity, and governance (later)

> **Evaluate first:** integrate with Entra ID and Okta (PAMX as a relying party and
> provisioning target, with step-up for privileged actions) instead of building our own SSO
> identity provider. Build only what those platforms don't cover for privileged access.

- **Single sign-on:** PAMX as the identity provider (SAML 2.0 and OIDC) to apps.
- **Adaptive MFA:** risk-based step-up, and passwordless (FIDO2/WebAuthn, push).
- **Workforce password management:** business app credentials.
- **Secure web sessions:** records and audits sensitive web app sessions.
- **Customer and B2B identity:** external user portals.
- **Directory and lifecycle:** directory services and joiner/mover/leaver provisioning (SCIM).
- **IGA:**
  - Access certification campaigns and user access reviews.
  - Role and policy management, including SoD rules.
  - Automated provisioning and deprovisioning.
  - Compliance reports: SOX, PCI DSS, ISO 27001, HIPAA, SBP and other central-bank frameworks.

## Platform-wide (built alongside every phase)

- **Admin:** single admin portal and unified audit across modules. Identity security
  intelligence dashboards.
- **SIEM:** syslog (CEF, LEEF, JSON) is done (`Backend/docs/phase1/LOG_FORWARDING.md`). Splunk,
  QRadar, Sentinel and Cortex XSIAM connectors of their own later.
- **ITSM:** ServiceNow and BMC Remedy are done (`Backend/docs/phase1/TICKET_SYSTEMS.md`): access
  requires a ticket that is open there. Jira later.
- **Signing in:** through any OpenID Connect or SAML 2.0 provider is done
  (`Backend/docs/phase1/SINGLE_SIGN_ON.md`). Security keys and passkeys: built
  (`Backend/docs/phase1/SECOND_STEP.md`). RADIUS and Duo: built, same page.
- **Automation:** REST API; Python SDK, `pamx` command and PowerShell module are done (`sdk/`).
  Java, .NET and Go SDKs and a Terraform provider later.
- **AI layer:** natural-language audit queries and policy recommendations.
- **AI agent identities:** controls for LLM agents that use privileged access.
- **MonetX:**
  - SSO.
  - Device inventory sync.
  - NCM and onboarding fetch device credentials from PAMX.
  - PAM alerts into MonetX.
  - Sessions launched from a MonetX device page.
