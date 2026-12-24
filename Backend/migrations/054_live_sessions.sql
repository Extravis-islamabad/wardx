-- Watching sessions while they run, and telling the people in them something.

-- One row per person and watch. The gateway sends its picture faster while someone watches.
CREATE TABLE IF NOT EXISTS access.session_watches (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id   UUID        NOT NULL REFERENCES access.sessions (id) ON DELETE CASCADE,
    user_id      UUID        NOT NULL REFERENCES iam.users (id),
    started_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_session_watches ON access.session_watches (session_id, last_seen_at);

CREATE TABLE IF NOT EXISTS access.session_messages (
    id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID        NOT NULL REFERENCES access.sessions (id) ON DELETE CASCADE,
    sent_by    UUID        NOT NULL REFERENCES iam.users (id),
    text       VARCHAR(500) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    -- When the gateway took it to put it on the screen.
    shown_at   TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS ix_session_messages_waiting ON access.session_messages (session_id)
    WHERE shown_at IS NULL;
