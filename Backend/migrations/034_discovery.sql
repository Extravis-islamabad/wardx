-- Discovery: scans that find systems on the network and accounts on systems PAMX already
-- reaches, what they found, and rules saying what to do with it.

CREATE SCHEMA IF NOT EXISTS discovery;

CREATE TABLE IF NOT EXISTS discovery.sources (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(120) NOT NULL,
    kind            VARCHAR(10)  NOT NULL CHECK (kind IN ('network', 'accounts')),
    -- kind 'network': the ranges to look at, and which ports.
    cidrs           TEXT[]       NOT NULL DEFAULT '{}',
    ports           INTEGER[]    NOT NULL DEFAULT '{}',
    -- kind 'accounts': the stored account PAMX logs in with, on that account's own target.
    account_id      UUID         REFERENCES inventory.accounts (id) ON DELETE CASCADE,
    interval_hours  INTEGER      CHECK (interval_hours BETWEEN 1 AND 8760),
    enabled         BOOLEAN      NOT NULL DEFAULT TRUE,
    -- Whose rights a scheduled scan works with: whoever saved the source last.
    owner_id        UUID         NOT NULL REFERENCES iam.users (id),
    due_at          TIMESTAMPTZ,
    started_at      TIMESTAMPTZ,
    last_run_at     TIMESTAMPTZ,
    last_ok         BOOLEAN,
    last_detail     TEXT,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_discovery_source CHECK (
        (kind = 'network' AND cardinality(cidrs) > 0 AND cardinality(ports) > 0
            AND account_id IS NULL)
        OR (kind = 'accounts' AND account_id IS NOT NULL)
    )
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_discovery_sources_name ON discovery.sources (LOWER(name));
CREATE INDEX IF NOT EXISTS ix_discovery_sources_due ON discovery.sources (due_at) WHERE due_at IS NOT NULL;

CREATE TABLE IF NOT EXISTS discovery.findings (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_id       UUID         NOT NULL REFERENCES discovery.sources (id) ON DELETE CASCADE,
    kind            VARCHAR(10)  NOT NULL CHECK (kind IN ('target', 'account')),
    -- A target: where it answers. An account: its name, on target_id.
    address         VARCHAR(255) NOT NULL,
    port            INTEGER      NOT NULL,
    platform        VARCHAR(40)  NOT NULL,
    protocol        VARCHAR(10)  NOT NULL,
    username        VARCHAR(255) NOT NULL DEFAULT '',
    privileged      BOOLEAN      NOT NULL DEFAULT FALSE,
    detail          TEXT,
    target_id       UUID         REFERENCES inventory.targets (id) ON DELETE CASCADE,
    status          VARCHAR(10)  NOT NULL DEFAULT 'new'
                    CHECK (status IN ('new', 'imported', 'ignored')),
    first_seen_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    last_seen_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_discovery_finding UNIQUE (source_id, kind, address, port, username)
);
CREATE INDEX IF NOT EXISTS ix_discovery_findings_status
    ON discovery.findings (status, kind, last_seen_at DESC);

CREATE TABLE IF NOT EXISTS discovery.rules (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name             VARCHAR(120) NOT NULL,
    position         INTEGER      NOT NULL DEFAULT 0,
    enabled          BOOLEAN      NOT NULL DEFAULT TRUE,
    kind             VARCHAR(10)  NOT NULL CHECK (kind IN ('target', 'account')),
    platform         VARCHAR(40),
    pattern          VARCHAR(255) NOT NULL DEFAULT '*',
    privileged_only  BOOLEAN      NOT NULL DEFAULT FALSE,
    action           VARCHAR(10)  NOT NULL CHECK (action IN ('import', 'ignore')),
    -- Accounts are imported into this folder, with the rights of whoever saved the rule last.
    safe_id          UUID         REFERENCES inventory.safes (id) ON DELETE CASCADE,
    owner_id         UUID         NOT NULL REFERENCES iam.users (id),
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_discovery_rule_folder
        CHECK (kind <> 'account' OR action <> 'import' OR safe_id IS NOT NULL)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_discovery_rules_name ON discovery.rules (LOWER(name));
