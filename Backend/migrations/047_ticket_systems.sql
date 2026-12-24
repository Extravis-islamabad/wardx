-- Ticket systems (ServiceNow, BMC Remedy): a folder can ask for a ticket that really exists there.

CREATE TABLE IF NOT EXISTS access.ticket_systems (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name             VARCHAR(120) NOT NULL,
    kind             VARCHAR(20)  NOT NULL CHECK (kind IN ('servicenow', 'remedy')),
    url              VARCHAR(500) NOT NULL,
    username         VARCHAR(255) NOT NULL,
    -- The password is sealed in the vault.
    secret_version   INTEGER      NOT NULL DEFAULT 0,
    -- Certificate authorities of its own; empty: the public ones.
    ca_pem           TEXT,
    -- Off: only the format of tickets is checked.
    enabled          BOOLEAN      NOT NULL DEFAULT TRUE,
    -- The ticket has to be assigned to whoever asks for access.
    assigned_only    BOOLEAN      NOT NULL DEFAULT FALSE,
    write_notes      BOOLEAN      NOT NULL DEFAULT TRUE,
    -- Remedy: which form holds which numbers, and its field names.
    forms            JSONB        NOT NULL DEFAULT '[]',
    last_problem     TEXT,
    last_checked_at  TIMESTAMPTZ,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_ticket_systems_name ON access.ticket_systems (LOWER(name));

ALTER TABLE inventory.safes
    ADD COLUMN IF NOT EXISTS ticket_system_id UUID REFERENCES access.ticket_systems (id);
ALTER TABLE access.requests
    ADD COLUMN IF NOT EXISTS ticket_system_id UUID
        REFERENCES access.ticket_systems (id) ON DELETE SET NULL;

-- What still has to be written on tickets.
CREATE TABLE IF NOT EXISTS access.ticket_notes (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    system_id   UUID         NOT NULL REFERENCES access.ticket_systems (id) ON DELETE CASCADE,
    ticket      VARCHAR(100) NOT NULL,
    body        TEXT         NOT NULL,
    attempts    INTEGER      NOT NULL DEFAULT 0,
    next_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_ticket_notes_next ON access.ticket_notes (next_at);
