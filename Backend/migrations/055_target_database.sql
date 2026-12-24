-- Oracle: the database (service name) a target's accounts belong to.
ALTER TABLE inventory.targets ADD COLUMN IF NOT EXISTS database VARCHAR(128);
