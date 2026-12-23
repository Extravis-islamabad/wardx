-- Folders can take their policies (approval and its levels, rotation, application access)
-- from the folder above, so a new subfolder of an approval folder is not open.
--
-- The inherited values are copied down, not looked up: every reader keeps using the folder's
-- own row. policy_inheritance.py copies them on create, on move and on each policy change.
-- Existing folders keep the policies they have.

ALTER TABLE inventory.safes ADD COLUMN IF NOT EXISTS inherit_policy BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE inventory.safes DROP CONSTRAINT IF EXISTS ck_safes_inherit_policy;
ALTER TABLE inventory.safes ADD CONSTRAINT ck_safes_inherit_policy
    CHECK (parent_id IS NOT NULL OR NOT inherit_policy);
