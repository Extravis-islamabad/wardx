-- A company's own system for the second step of signing in: a RADIUS server, or Duo. One a
-- company: which of two to ask would otherwise be anybody's guess.

CREATE TABLE IF NOT EXISTS iam.second_step_provider (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    single          BOOLEAN      NOT NULL DEFAULT TRUE UNIQUE CHECK (single),
    kind            VARCHAR(10)  NOT NULL CHECK (kind IN ('radius', 'duo')),
    -- What people call it: "Send a request to <name>".
    name            VARCHAR(60)  NOT NULL,
    enabled         BOOLEAN      NOT NULL DEFAULT TRUE,
    -- Built-in roles by name and custom ones by ID. Empty: everyone.
    roles           JSONB        NOT NULL DEFAULT '[]',
    -- What the system knows people by.
    send_name       VARCHAR(10)  NOT NULL DEFAULT 'username'
                    CHECK (send_name IN ('username', 'email')),
    -- RADIUS: host or host:port, asked in this order.
    servers         JSONB        NOT NULL DEFAULT '[]',
    -- RADIUS: sent instead of a code to have the server ask the person's phone. Empty: it cannot.
    push_word       VARCHAR(60)  NOT NULL DEFAULT '',
    timeout_seconds INTEGER      NOT NULL DEFAULT 30 CHECK (timeout_seconds BETWEEN 3 AND 60),
    -- Duo.
    api_host        VARCHAR(253) NOT NULL DEFAULT '',
    client_id       VARCHAR(60)  NOT NULL DEFAULT '',
    -- The shared secret or secret key, sealed in the vault.
    secret_version  INTEGER      NOT NULL DEFAULT 0,
    last_problem    TEXT,
    last_problem_at TIMESTAMPTZ,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
