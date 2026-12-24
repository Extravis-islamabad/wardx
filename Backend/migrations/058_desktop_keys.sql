-- Whether the keys typed into a folder's remote desktops and web sites are kept in the recording.
-- Off unless an administrator turns it on: passwords typed on the remote screen are among them.
ALTER TABLE inventory.safes
    ADD COLUMN IF NOT EXISTS desktop_keys BOOLEAN NOT NULL DEFAULT FALSE;
