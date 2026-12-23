-- Folders: safes become a tree (Delinea-style folders), and people get their own shelf
-- (starred and recently opened accounts).
--
-- Additive only: every existing safe stays where it is, as a root folder with its own members.
--
-- permission_source_id names the safe whose members apply to this one: itself, or the nearest
-- ancestor that does not inherit. It is kept up to date on create and move, so a permission
-- check is one join however deep the tree is.

ALTER TABLE inventory.safes ADD COLUMN IF NOT EXISTS parent_id UUID
    REFERENCES inventory.safes (id) ON DELETE RESTRICT;
ALTER TABLE inventory.safes ADD COLUMN IF NOT EXISTS inherit_permissions BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE inventory.safes ADD COLUMN IF NOT EXISTS permission_source_id UUID
    REFERENCES inventory.safes (id) ON DELETE RESTRICT;
UPDATE inventory.safes SET permission_source_id = id WHERE permission_source_id IS NULL;

-- A row inserted without a source gets the right one.
CREATE OR REPLACE FUNCTION inventory.set_permission_source() RETURNS trigger AS $$
BEGIN
    IF NEW.permission_source_id IS NULL THEN
        IF NEW.inherit_permissions THEN
            SELECT permission_source_id INTO NEW.permission_source_id
                FROM inventory.safes WHERE id = NEW.parent_id;
        ELSE
            NEW.permission_source_id := NEW.id;
        END IF;
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_safes_permission_source ON inventory.safes;
CREATE TRIGGER trg_safes_permission_source BEFORE INSERT ON inventory.safes
    FOR EACH ROW EXECUTE FUNCTION inventory.set_permission_source();
ALTER TABLE inventory.safes ALTER COLUMN permission_source_id SET NOT NULL;

ALTER TABLE inventory.safes DROP CONSTRAINT IF EXISTS ck_safes_parent;
ALTER TABLE inventory.safes ADD CONSTRAINT ck_safes_parent
    CHECK (parent_id IS DISTINCT FROM id AND (parent_id IS NOT NULL OR NOT inherit_permissions));
ALTER TABLE inventory.safes DROP CONSTRAINT IF EXISTS ck_safes_permission_source;
ALTER TABLE inventory.safes ADD CONSTRAINT ck_safes_permission_source
    CHECK (inherit_permissions = (permission_source_id <> id));

CREATE INDEX IF NOT EXISTS ix_safes_parent ON inventory.safes (parent_id);
CREATE INDEX IF NOT EXISTS ix_safes_permission_source ON inventory.safes (permission_source_id);

-- Names are unique among siblings, no longer across the whole vault.
DROP INDEX IF EXISTS inventory.uq_safes_name;
CREATE UNIQUE INDEX IF NOT EXISTS uq_safes_sibling_name ON inventory.safes
    (COALESCE(parent_id, '00000000-0000-0000-0000-000000000000'::uuid), LOWER(name));

-- Each person's shelf: what they starred, and what they opened (never a secret value).
CREATE TABLE IF NOT EXISTS inventory.account_stars (
    user_id     UUID        NOT NULL REFERENCES iam.users (id) ON DELETE CASCADE,
    account_id  UUID        NOT NULL REFERENCES inventory.accounts (id) ON DELETE CASCADE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, account_id)
);
CREATE INDEX IF NOT EXISTS ix_account_stars_account ON inventory.account_stars (account_id);

CREATE TABLE IF NOT EXISTS inventory.account_opens (
    user_id         UUID        NOT NULL REFERENCES iam.users (id) ON DELETE CASCADE,
    account_id      UUID        NOT NULL REFERENCES inventory.accounts (id) ON DELETE CASCADE,
    open_count      INTEGER     NOT NULL DEFAULT 1,
    last_opened_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, account_id)
);
CREATE INDEX IF NOT EXISTS ix_account_opens_account ON inventory.account_opens (account_id);
CREATE INDEX IF NOT EXISTS ix_account_opens_recent
    ON inventory.account_opens (user_id, last_opened_at DESC);
