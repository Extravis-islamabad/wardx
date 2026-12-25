-- Extra locks: a credential under one opens only with the lock password of one of its people.
-- PAMX holds no key to it, so neither an administrator nor the server alone can read it.

-- Each person's own key pair (ML-KEM-1024). The private half is sealed with their lock password,
-- and that again in the vault (owner type 'lock_key').
CREATE TABLE IF NOT EXISTS vault.lock_keys (
    user_id         UUID PRIMARY KEY REFERENCES iam.users (id) ON DELETE CASCADE,
    public_key      BYTEA       NOT NULL,
    secret_version  INTEGER     NOT NULL,
    failed_attempts INTEGER     NOT NULL DEFAULT 0,
    locked_until    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- A lock has a key pair too: anybody may store a password for it, only its people open one.
CREATE TABLE IF NOT EXISTS vault.extra_locks (
    id          UUID PRIMARY KEY,
    name        VARCHAR(100) NOT NULL UNIQUE,
    description TEXT,
    public_key  BYTEA        NOT NULL,
    created_by  UUID REFERENCES iam.users (id) ON DELETE SET NULL,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS vault.extra_lock_members (
    lock_id    UUID        NOT NULL REFERENCES vault.extra_locks (id) ON DELETE CASCADE,
    -- Without their own key they cannot be members.
    user_id    UUID        NOT NULL REFERENCES vault.lock_keys (user_id) ON DELETE CASCADE,
    -- The lock's private key, for this person's key pair.
    sealed_key BYTEA       NOT NULL,
    added_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (lock_id, user_id)
);

ALTER TABLE inventory.accounts ADD COLUMN IF NOT EXISTS extra_lock_id UUID
    REFERENCES vault.extra_locks (id) ON DELETE RESTRICT;
CREATE INDEX IF NOT EXISTS ix_accounts_extra_lock ON inventory.accounts (extra_lock_id)
    WHERE extra_lock_id IS NOT NULL;
