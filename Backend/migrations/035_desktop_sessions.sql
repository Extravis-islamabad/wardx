-- Remote desktop (RDP) sessions in the browser.
--
-- A browser cannot send the sign-in token when it opens a WebSocket, so the API hands out a
-- ticket: one use, valid for seconds, only its hash is kept.

ALTER TABLE access.sessions DROP CONSTRAINT IF EXISTS sessions_mode_check;
ALTER TABLE access.sessions ADD CONSTRAINT sessions_mode_check
    CHECK (mode IN ('shell', 'exec', 'desktop'));

CREATE TABLE IF NOT EXISTS access.desktop_tickets (
    token_hash  CHAR(64)    PRIMARY KEY,
    user_id     UUID        NOT NULL REFERENCES iam.users (id) ON DELETE CASCADE,
    account_id  UUID        NOT NULL REFERENCES inventory.accounts (id) ON DELETE CASCADE,
    source_ip   VARCHAR(64),
    expires_at  TIMESTAMPTZ NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_desktop_tickets_expires ON access.desktop_tickets (expires_at);
