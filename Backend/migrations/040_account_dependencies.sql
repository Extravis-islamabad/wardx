-- Where an account's password is stored a second time: Windows services, scheduled tasks and
-- IIS application pools that run as it. PAMX gives them each new password once it is proven.

CREATE TABLE IF NOT EXISTS access.account_dependencies (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id      UUID         NOT NULL REFERENCES inventory.accounts (id) ON DELETE CASCADE,
    -- The Windows computer it is on, and the administrator PAMX signs in there with.
    target_id       UUID         NOT NULL REFERENCES inventory.targets (id) ON DELETE CASCADE,
    via_account_id  UUID         REFERENCES inventory.accounts (id) ON DELETE SET NULL,
    kind            VARCHAR(20)  NOT NULL CHECK (kind IN ('service', 'task', 'app_pool')),
    name            VARCHAR(400) NOT NULL,
    -- Services: restart a running one so that it uses the new password at once.
    restart         BOOLEAN      NOT NULL DEFAULT TRUE,
    -- The last secret version it was given; the one the attempts below are about.
    applied_version INTEGER      NOT NULL,
    tried_version   INTEGER      NOT NULL DEFAULT 0,
    attempts        INTEGER      NOT NULL DEFAULT 0,
    not_before      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    -- It has the password, but did not come back up: start it on the next attempt.
    needs_start     BOOLEAN      NOT NULL DEFAULT FALSE,
    detail          TEXT,
    updated_at      TIMESTAMPTZ,
    created_by      UUID         REFERENCES iam.users (id),
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_account_dependencies
    ON access.account_dependencies (account_id, target_id, kind, LOWER(name));
CREATE INDEX IF NOT EXISTS ix_account_dependencies_due ON access.account_dependencies (not_before);
