-- Custom roles: a named set of permissions an administrator defines and gives to people,
-- in place of the bundle their built-in role would give them.
--
-- iam.users.role stays the built-in role: folder memberships by role and the directory
-- mapping keep using it, and a person with a custom role counts as 'user' there.

CREATE TABLE IF NOT EXISTS iam.roles (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name          VARCHAR(60)  NOT NULL,
    description   TEXT,
    permissions   TEXT[]       NOT NULL DEFAULT '{}',
    requires_mfa  BOOLEAN      NOT NULL DEFAULT FALSE,
    created_by    UUID         REFERENCES iam.users (id),
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_roles_name ON iam.roles (LOWER(name));

ALTER TABLE iam.users ADD COLUMN IF NOT EXISTS custom_role_id UUID
    REFERENCES iam.roles (id) ON DELETE RESTRICT;
ALTER TABLE iam.users DROP CONSTRAINT IF EXISTS ck_users_custom_role;
ALTER TABLE iam.users ADD CONSTRAINT ck_users_custom_role
    CHECK (custom_role_id IS NULL OR role = 'user');
CREATE INDEX IF NOT EXISTS ix_users_custom_role ON iam.users (custom_role_id)
    WHERE custom_role_id IS NOT NULL;
