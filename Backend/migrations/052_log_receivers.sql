-- Where the audit trail is sent as it grows: a SIEM or log server, by syslog.

CREATE TABLE IF NOT EXISTS notify.log_receivers (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(80)  NOT NULL,
    enabled         BOOLEAN      NOT NULL DEFAULT TRUE,
    host            VARCHAR(253) NOT NULL,
    port            INTEGER      NOT NULL CHECK (port BETWEEN 1 AND 65535),
    transport       VARCHAR(5)   NOT NULL CHECK (transport IN ('udp', 'tcp', 'tls')),
    format          VARCHAR(5)   NOT NULL CHECK (format IN ('cef', 'leef', 'json')),
    -- TCP and TLS: each message with its length before it (RFC 6587), not a line end after it.
    counted         BOOLEAN      NOT NULL DEFAULT FALSE,
    ca_pem          TEXT,
    -- Opening pages, which is most of the trail.
    with_views      BOOLEAN      NOT NULL DEFAULT FALSE,
    -- The last event it was sent. The trail is never thinned out, so nothing is lost while a
    -- receiver is away.
    after_seq       BIGINT       NOT NULL,
    next_at         TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    last_sent_at    TIMESTAMPTZ,
    failing_since   TIMESTAMPTZ,
    last_problem    TEXT,
    -- That it does not work has been said.
    told            BOOLEAN      NOT NULL DEFAULT FALSE,
    owner_id        UUID         NOT NULL,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_log_receivers_name ON notify.log_receivers (LOWER(name));
