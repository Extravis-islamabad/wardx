-- What may cross between a remote desktop and the person's own computer, decided per folder:
-- any of paste, copy, upload, download. None unless an administrator allows it.

ALTER TABLE inventory.safes
    ADD COLUMN IF NOT EXISTS desktop_transfers TEXT[] NOT NULL DEFAULT '{}';
ALTER TABLE inventory.safes DROP CONSTRAINT IF EXISTS safes_desktop_transfers_check;
ALTER TABLE inventory.safes ADD CONSTRAINT safes_desktop_transfers_check
    CHECK (desktop_transfers <@ ARRAY['paste', 'copy', 'upload', 'download']);

-- What did cross. Contents are never kept, and copied text has no hash: it may be a password.
CREATE TABLE IF NOT EXISTS access.session_transfers (
    id              BIGSERIAL PRIMARY KEY,
    session_id      UUID        NOT NULL REFERENCES access.sessions (id) ON DELETE CASCADE,
    occurred_at     TIMESTAMPTZ NOT NULL,
    offset_seconds  DOUBLE PRECISION NOT NULL,
    action          VARCHAR(10) NOT NULL CHECK (action IN ('paste', 'copy', 'upload', 'download')),
    file_name       TEXT,
    size_bytes      BIGINT      NOT NULL,
    sha256          CHAR(64),
    completed       BOOLEAN     NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_session_transfers_session
    ON access.session_transfers (session_id, id);
