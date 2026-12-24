-- Notifications by e-mail, through the company's own mail server.

CREATE TABLE IF NOT EXISTS notify.mail_server (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    single          BOOLEAN      NOT NULL DEFAULT TRUE UNIQUE CHECK (single),
    enabled         BOOLEAN      NOT NULL DEFAULT TRUE,
    host            VARCHAR(253) NOT NULL,
    port            INTEGER      NOT NULL CHECK (port BETWEEN 1 AND 65535),
    security        VARCHAR(10)  NOT NULL CHECK (security IN ('tls', 'starttls', 'none')),
    ca_pem          TEXT,
    -- Empty: the server asks for no login. The password is sealed in the vault.
    username        VARCHAR(255) NOT NULL DEFAULT '',
    secret_version  INTEGER      NOT NULL DEFAULT 0,
    from_address    VARCHAR(255) NOT NULL,
    from_name       VARCHAR(80)  NOT NULL DEFAULT 'PAMX',
    -- For the link in each message.
    console_url     VARCHAR(500) NOT NULL,
    -- Messages say only that there is something, not what.
    brief           BOOLEAN      NOT NULL DEFAULT FALSE,
    last_sent_at    TIMESTAMPTZ,
    last_problem    TEXT,
    last_problem_at TIMESTAMPTZ,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- What people do not want by e-mail. No row: they get everything.
CREATE TABLE IF NOT EXISTS notify.mail_preferences (
    user_id UUID PRIMARY KEY REFERENCES iam.users (id) ON DELETE CASCADE,
    without TEXT[] NOT NULL DEFAULT '{}'
);

-- When to try mailing a notification next; NULL: not, or not any more.
ALTER TABLE notify.notifications ADD COLUMN IF NOT EXISTS mail_next_at TIMESTAMPTZ;
ALTER TABLE notify.notifications ADD COLUMN IF NOT EXISTS mail_attempts INTEGER NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS ix_notifications_mail ON notify.notifications (mail_next_at)
    WHERE mail_next_at IS NOT NULL;
