-- Security keys and passkeys (WebAuthn) as the second step of signing in. ``user_mfa.enabled``
-- keeps meaning "has a second step of their own"; ``totp_on`` says that an app is part of it.

ALTER TABLE iam.user_mfa ADD COLUMN IF NOT EXISTS totp_on BOOLEAN NOT NULL DEFAULT FALSE;
UPDATE iam.user_mfa SET totp_on = TRUE WHERE enabled AND NOT totp_on;

CREATE TABLE IF NOT EXISTS iam.security_keys (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       UUID         NOT NULL REFERENCES iam.users (id) ON DELETE CASCADE,
    name          VARCHAR(80)  NOT NULL,
    -- The console's host name it was made at. It works nowhere else.
    host          VARCHAR(253) NOT NULL,
    -- WebAuthn's attested credential data: the key's ID and public key.
    credential    BYTEA        NOT NULL,
    credential_id BYTEA        NOT NULL UNIQUE,
    sign_count    BIGINT       NOT NULL DEFAULT 0,
    last_used_at  TIMESTAMPTZ,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_security_keys_user ON iam.security_keys (user_id);

-- What a key was asked to sign: once, for minutes.
CREATE TABLE IF NOT EXISTS iam.key_challenges (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id    UUID         NOT NULL REFERENCES iam.users (id) ON DELETE CASCADE,
    purpose    VARCHAR(10)  NOT NULL CHECK (purpose IN ('add', 'sign_in', 'confirm')),
    origin     VARCHAR(300) NOT NULL,
    state      JSONB        NOT NULL,
    expires_at TIMESTAMPTZ  NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_key_challenges_expires ON iam.key_challenges (expires_at);
