-- Files kept with an account: certificates, licences, configurations. What is in them is in the
-- vault (vault.secrets, owner_type 'account_file', owner_id = id).
CREATE TABLE IF NOT EXISTS inventory.account_files (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id  UUID         NOT NULL REFERENCES inventory.accounts (id) ON DELETE CASCADE,
    name        VARCHAR(200) NOT NULL,
    size        INTEGER      NOT NULL,
    sha256      CHAR(64)     NOT NULL,
    uploaded_by UUID         REFERENCES iam.users (id),
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_account_files_name
    ON inventory.account_files (account_id, lower(name));
