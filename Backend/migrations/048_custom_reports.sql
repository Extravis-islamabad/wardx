-- Reports people put together themselves: which data, columns and conditions (never SQL).

CREATE TABLE IF NOT EXISTS reports.custom_reports (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name         VARCHAR(120) NOT NULL,
    description  TEXT,
    definition   JSONB        NOT NULL,
    -- Whoever saved it last.
    owner_id     UUID         NOT NULL REFERENCES iam.users (id),
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_custom_reports_name ON reports.custom_reports (LOWER(name));

ALTER TABLE reports.schedules
    ADD COLUMN IF NOT EXISTS custom_id UUID REFERENCES reports.custom_reports (id);
ALTER TABLE reports.schedules DROP CONSTRAINT IF EXISTS schedules_kind_check;
ALTER TABLE reports.schedules ADD CONSTRAINT schedules_kind_check CHECK (
    kind IN ('activity', 'credential_use', 'folder_access', 'passwords')
    OR (kind = 'custom' AND custom_id IS NOT NULL)
);
-- What a custom report's file is about: downloading it may need more than audit.view.
ALTER TABLE reports.files ADD COLUMN IF NOT EXISTS dataset VARCHAR(40);
