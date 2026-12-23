-- Secret templates: which extra fields an account of a kind has, besides its user name and
-- secret. Plain values live on the account; secret ones are sealed together as one document in
-- vault.secrets (owner_type 'account_fields', version accounts.fields_version).

CREATE TABLE IF NOT EXISTS inventory.secret_templates (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name         VARCHAR(80)  NOT NULL,
    description  TEXT,
    -- The type of the account's main secret (inventory.accounts.secret_type).
    secret_type  VARCHAR(20)  NOT NULL DEFAULT 'password',
    -- Ordered: [{key, label, kind, secret, required, help, options}]
    fields       JSONB        NOT NULL DEFAULT '[]',
    created_by   UUID         REFERENCES iam.users (id),
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_secret_templates_name
    ON inventory.secret_templates (LOWER(name));

ALTER TABLE inventory.accounts
    ADD COLUMN IF NOT EXISTS template_id UUID
        REFERENCES inventory.secret_templates (id) ON DELETE RESTRICT,
    ADD COLUMN IF NOT EXISTS field_values JSONB NOT NULL DEFAULT '{}',
    -- Keys of the secret fields that hold a value, so nothing is decrypted to know it.
    ADD COLUMN IF NOT EXISTS secret_fields TEXT[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS fields_version INTEGER NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS ix_accounts_template ON inventory.accounts (template_id)
    WHERE template_id IS NOT NULL;

-- A starting set; administrators change or delete them freely.
INSERT INTO inventory.secret_templates (name, description, secret_type, fields) VALUES
('Network device login', 'Router, switch or firewall login.', 'password', '[
  {"key":"enable_password","label":"Enable password","kind":"text","secret":true},
  {"key":"site","label":"Site","kind":"text"},
  {"key":"serial_number","label":"Serial number","kind":"text"}]'),
('Windows account', 'Local or domain account.', 'password', '[
  {"key":"domain","label":"Domain","kind":"text","help":"Empty for a local account"},
  {"key":"used_for","label":"Used for","kind":"notes"}]'),
('Database account', 'Login of a database server.', 'password', '[
  {"key":"database","label":"Database","kind":"text","required":true},
  {"key":"port","label":"Port","kind":"number"},
  {"key":"environment","label":"Environment","kind":"choice","options":["Production","Test","Development"]}]'),
('Website login', 'Login of a web console or cloud service.', 'password', '[
  {"key":"url","label":"Web address","kind":"url","required":true},
  {"key":"recovery_codes","label":"Recovery codes","kind":"notes","secret":true}]'),
('SSH key', 'Private key with its passphrase.', 'ssh_key', '[
  {"key":"passphrase","label":"Passphrase","kind":"text","secret":true},
  {"key":"public_key","label":"Public key","kind":"notes"}]'),
('API key', 'Key or token of an application.', 'api_key', '[
  {"key":"key_id","label":"Key id","kind":"text"},
  {"key":"url","label":"API address","kind":"url"}]')
ON CONFLICT DO NOTHING;
