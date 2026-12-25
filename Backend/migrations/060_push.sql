-- Notifications on people's phones and computers, through the push service of their browser.

-- What tells the push services that a message is from this PAMX. The private half is sealed in the
-- vault; a new pair would silence every device.
CREATE TABLE IF NOT EXISTS notify.push_key (
    id         UUID PRIMARY KEY,
    single     BOOLEAN      NOT NULL DEFAULT TRUE UNIQUE CHECK (single),
    public_key VARCHAR(100) NOT NULL,
    created_at TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS notify.push_devices (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      UUID          NOT NULL REFERENCES iam.users (id) ON DELETE CASCADE,
    name         VARCHAR(100)  NOT NULL,
    -- The device's address at its push service, and the keys only it can read messages with.
    endpoint     VARCHAR(1000) NOT NULL UNIQUE,
    p256dh       VARCHAR(100)  NOT NULL,
    auth         VARCHAR(30)   NOT NULL,
    -- The console it was turned on in; push services want to know who to turn to.
    console_url  VARCHAR(300)  NOT NULL,
    created_at   TIMESTAMPTZ   NOT NULL DEFAULT NOW(),
    last_sent_at TIMESTAMPTZ,
    last_problem TEXT
);
CREATE INDEX IF NOT EXISTS ix_push_devices_user ON notify.push_devices (user_id);

-- When to try pushing a notification next; NULL: not, or not any more.
ALTER TABLE notify.notifications ADD COLUMN IF NOT EXISTS push_next_at TIMESTAMPTZ;
ALTER TABLE notify.notifications ADD COLUMN IF NOT EXISTS push_attempts INTEGER NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS ix_notifications_push ON notify.notifications (push_next_at)
    WHERE push_next_at IS NOT NULL;
