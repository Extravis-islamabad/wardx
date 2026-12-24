-- Apps a person connected to PAMX: the browser extension, the desktop client. Each has tokens of
-- its own that reach only what that kind of app needs, and can be disconnected alone.
CREATE TABLE IF NOT EXISTS iam.connected_apps (
    id              UUID PRIMARY KEY,
    user_id         UUID         NOT NULL REFERENCES iam.users (id) ON DELETE CASCADE,
    kind            VARCHAR(10)  NOT NULL CHECK (kind IN ('browser', 'desktop')),
    name            VARCHAR(100) NOT NULL,
    -- The user's token_version it was connected at; signing out of the console carries it along.
    token_version   INTEGER      NOT NULL,
    mfa_proven      BOOLEAN      NOT NULL,
    ends_at         TIMESTAMPTZ,
    -- Until the app has collected its tokens.
    code_hash       CHAR(64)     UNIQUE,
    challenge       VARCHAR(100),
    code_expires_at TIMESTAMPTZ,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    last_used_at    TIMESTAMPTZ,
    last_ip         VARCHAR(64),
    ended_at        TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_connected_apps_user ON iam.connected_apps (user_id) WHERE ended_at IS NULL;
