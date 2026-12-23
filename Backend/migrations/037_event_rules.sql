-- Event rules: when something is written to the audit trail, tell people, call a web address
-- or change the account's password.

CREATE TABLE IF NOT EXISTS notify.event_rules (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name             VARCHAR(120) NOT NULL,
    enabled          BOOLEAN      NOT NULL DEFAULT TRUE,
    -- Audit actions, * for any text: secret.reveal, session.*
    actions          TEXT[]       NOT NULL CHECK (cardinality(actions) > 0),
    outcome          VARCHAR(10)  CHECK (outcome IN ('success', 'failure')),
    -- Only events in this folder and the folders below it.
    safe_id          UUID         REFERENCES inventory.safes (id) ON DELETE CASCADE,
    recipients       UUID[]       NOT NULL DEFAULT '{}',
    -- The address itself may hold a token, so it is sealed in the vault; this is its host.
    webhook_host     VARCHAR(255),
    webhook_version  INTEGER      NOT NULL DEFAULT 0,
    change_password  BOOLEAN      NOT NULL DEFAULT FALSE,
    -- Whose rights it works with: whoever saved it last.
    owner_id         UUID         NOT NULL REFERENCES iam.users (id),
    match_count      BIGINT       NOT NULL DEFAULT 0,
    last_matched_at  TIMESTAMPTZ,
    -- The last thing that went wrong; empty again once it works.
    last_problem     TEXT,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_event_rules_name ON notify.event_rules (LOWER(name));

-- How far the trail has been read. Starts at the end: rules never act on the past.
CREATE TABLE IF NOT EXISTS notify.event_cursor (
    only_row  BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (only_row),
    last_seq  BIGINT  NOT NULL
);
INSERT INTO notify.event_cursor (last_seq)
    SELECT COALESCE(MAX(seq), 0) FROM audit.events ON CONFLICT DO NOTHING;

-- What rules still have to do outside this database's transaction.
CREATE TABLE IF NOT EXISTS notify.event_tasks (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rule_id     UUID         NOT NULL REFERENCES notify.event_rules (id) ON DELETE CASCADE,
    kind        VARCHAR(20)  NOT NULL CHECK (kind IN ('webhook', 'change_password')),
    payload     JSONB        NOT NULL,
    attempts    INTEGER      NOT NULL DEFAULT 0,
    next_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_event_tasks_next ON notify.event_tasks (next_at);
