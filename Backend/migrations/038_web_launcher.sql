-- Web sessions: a site opened in a browser on the server, signed in with the stored password.

ALTER TABLE access.sessions DROP CONSTRAINT IF EXISTS sessions_mode_check;
ALTER TABLE access.sessions ADD CONSTRAINT sessions_mode_check
    CHECK (mode IN ('shell', 'exec', 'desktop', 'web'));

-- How to sign in to a site: its path, the fields when they are not found by themselves, and the
-- other hosts it needs.
ALTER TABLE inventory.targets
    ADD COLUMN IF NOT EXISTS web_login JSONB NOT NULL DEFAULT '{}'::jsonb;
