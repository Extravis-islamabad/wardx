-- Reports that PAMX makes by itself, and the files it made.

CREATE SCHEMA IF NOT EXISTS reports;

CREATE TABLE IF NOT EXISTS reports.schedules (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(120) NOT NULL,
    kind            VARCHAR(20)  NOT NULL
                    CHECK (kind IN ('activity', 'credential_use', 'folder_access', 'passwords')),
    frequency       VARCHAR(10)  NOT NULL CHECK (frequency IN ('daily', 'weekly', 'monthly')),
    -- Local time in time_zone. Weekday 0 is Monday.
    hour            INTEGER      NOT NULL CHECK (hour BETWEEN 0 AND 23),
    weekday         INTEGER      NOT NULL DEFAULT 0 CHECK (weekday BETWEEN 0 AND 6),
    month_day       INTEGER      NOT NULL DEFAULT 1 CHECK (month_day BETWEEN 1 AND 28),
    time_zone       VARCHAR(64)  NOT NULL DEFAULT 'UTC',
    enabled         BOOLEAN      NOT NULL DEFAULT TRUE,
    -- Told in the console when a report is ready.
    recipients      UUID[]       NOT NULL DEFAULT '{}',
    -- Whose rights it runs with: whoever saved it last.
    owner_id        UUID         NOT NULL REFERENCES iam.users (id),
    due_at          TIMESTAMPTZ,
    started_at      TIMESTAMPTZ,
    last_run_at     TIMESTAMPTZ,
    last_ok         BOOLEAN,
    last_detail     TEXT,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_report_schedules_name ON reports.schedules (LOWER(name));

CREATE TABLE IF NOT EXISTS reports.files (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    schedule_id     UUID         NOT NULL REFERENCES reports.schedules (id) ON DELETE CASCADE,
    name            VARCHAR(120) NOT NULL,
    kind            VARCHAR(20)  NOT NULL,
    period_from     TIMESTAMPTZ,
    period_to       TIMESTAMPTZ  NOT NULL,
    row_count       INTEGER      NOT NULL,
    -- More rows matched than a report holds.
    truncated       BOOLEAN      NOT NULL DEFAULT FALSE,
    size_bytes      INTEGER      NOT NULL,
    sha256          VARCHAR(64)  NOT NULL,
    content         BYTEA        NOT NULL,  -- CSV, gzip
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_report_files_schedule ON reports.files (schedule_id, created_at DESC);
