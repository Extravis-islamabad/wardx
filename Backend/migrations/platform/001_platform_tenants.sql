-- The companies (tenants) of this installation. Runs on the main database only.
--
-- Each company has a database of its own, with its users, vault, sessions and audit trail.
-- The first company, 'default', is the main database itself (database_name is NULL): an
-- installation that never adds another one works as it always has.
-- The companies' keys stay here, in keystore.tenant_keys, wrapped by the master key: a copy
-- of a company's database holds no key at all.

CREATE SCHEMA IF NOT EXISTS platform;

CREATE TABLE IF NOT EXISTS platform.tenants (
    id            UUID         PRIMARY KEY,
    code          VARCHAR(40)  NOT NULL UNIQUE,
    name          VARCHAR(120) NOT NULL,
    database_name VARCHAR(63)  UNIQUE,
    state         VARCHAR(12)  NOT NULL
                  CHECK (state IN ('provisioning', 'active', 'suspended')),
    created_by    UUID,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_tenants_code CHECK (code ~ '^[a-z0-9]([a-z0-9-]*[a-z0-9])$'),
    -- The main database's own company cannot be locked out of the installation.
    CONSTRAINT ck_tenants_default CHECK (database_name IS NOT NULL OR state = 'active')
);

INSERT INTO platform.tenants (id, code, name, database_name, state)
VALUES ('00000000-0000-0000-0000-000000000001', 'default', 'Main company', NULL, 'active')
ON CONFLICT DO NOTHING;
