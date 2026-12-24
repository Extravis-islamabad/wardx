-- Personal folders: one per person, for passwords only they use.
--
-- A personal entry is an account on a target of its own, both marked with their owner. Such a
-- target is hidden from the inventory and never opened, rotated or scanned.

ALTER TABLE inventory.safes ADD COLUMN IF NOT EXISTS owner_id UUID REFERENCES iam.users (id);
CREATE UNIQUE INDEX IF NOT EXISTS uq_safes_owner ON inventory.safes (owner_id)
    WHERE owner_id IS NOT NULL;

ALTER TABLE inventory.targets ADD COLUMN IF NOT EXISTS owner_id UUID REFERENCES iam.users (id);
-- Names stay unique across the inventory; a personal one is unique only for its owner.
DROP INDEX IF EXISTS inventory.uq_targets_name;
CREATE UNIQUE INDEX IF NOT EXISTS uq_targets_name ON inventory.targets (LOWER(name))
    WHERE owner_id IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_targets_personal_name
    ON inventory.targets (owner_id, LOWER(name)) WHERE owner_id IS NOT NULL;
