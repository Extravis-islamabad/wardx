-- Password changers an administrator writes: what PAMX types on a device it has no built-in
-- changer for. Targets of the platform 'generic' name the one they use (ROTATION.md §19).

CREATE TABLE IF NOT EXISTS inventory.password_changers (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name         VARCHAR(80)  NOT NULL,
    description  TEXT,
    -- {prompt_ends, setup[], change[], reset[], save[], errors[], success[]};
    -- a line is {send, wait, must_show} (src/contracts/dto/rotation/changer_dto.py).
    script       JSONB        NOT NULL,
    created_by   UUID         REFERENCES iam.users (id),
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_password_changers_name
    ON inventory.password_changers (LOWER(name));

ALTER TABLE inventory.targets
    ADD COLUMN IF NOT EXISTS changer_id UUID
        REFERENCES inventory.password_changers (id) ON DELETE RESTRICT;
CREATE INDEX IF NOT EXISTS ix_targets_changer ON inventory.targets (changer_id)
    WHERE changer_id IS NOT NULL;

-- Starting points from the vendors' documentation, not tried on real devices.
INSERT INTO inventory.password_changers (name, description, script) VALUES
('Arista EOS', 'From documentation, not yet tried on a device.', '{
  "prompt_ends": ">#", "setup": ["enable", "terminal length 0"], "change": [],
  "reset": [
    {"send": "show running-config section username", "must_show": "username {username} "},
    {"send": "configure"}, {"send": "username {username} secret {new}"}, {"send": "end"}],
  "save": [{"send": "write memory"}], "errors": ["% "], "success": []}'),
('Check Point Gaia', 'Gaia clish. From documentation, not yet tried on a device.', '{
  "prompt_ends": ">", "setup": ["set clienv rows 0"], "change": [],
  "reset": [
    {"send": "show user {username}", "must_show": "{username}"},
    {"send": "set user {username} newpass {new}"}],
  "save": [{"send": "save config"}], "errors": ["Invalid", "Failed", "NMS"], "success": []}'),
('F5 BIG-IP (bash)', 'A login that lands in bash. From documentation, not yet tried on a device.', '{
  "prompt_ends": "#", "setup": [], "change": [],
  "reset": [
    {"send": "tmsh -q list auth user {username} one-line", "must_show": "auth user {username} {"},
    {"send": "tmsh modify auth user {username} password ''{new}''"}],
  "save": [{"send": "tmsh save sys config"}],
  "errors": ["error", "not found", "bad password"], "success": []}'),
('VMware ESXi', 'Needs SSH switched on at the host. From documentation, not yet tried on a device.', '{
  "prompt_ends": "]#", "setup": [], "change": [],
  "reset": [
    {"send": "esxcli system account list", "must_show": "{username} "},
    {"send": "esxcli system account set -i {username} -p ''{new}'' -c ''{new}''"}],
  "save": [], "errors": ["error", "weak password", "not found"], "success": []}'),
('NetApp ONTAP', 'From documentation, not yet tried on a device.', '{
  "prompt_ends": ">", "setup": ["rows 0"], "change": [],
  "reset": [
    {"send": "security login password -username {username}"},
    {"wait": "Enter a new password", "send": "{new}"},
    {"wait": "Enter it again", "send": "{new}"}],
  "save": [], "errors": ["Error:"], "success": []}'),
('VyOS and EdgeOS', 'From documentation, not yet tried on a device.', '{
  "prompt_ends": "$#", "setup": ["terminal length 0"], "change": [],
  "reset": [
    {"send": "configure"},
    {"send": "run show configuration commands | match ''login user {username} ''", "must_show": "user {username} "},
    {"send": "set system login user {username} authentication plaintext-password ''{new}''"},
    {"send": "commit"}],
  "save": [{"send": "save"}, {"send": "exit"}],
  "errors": ["is not valid", "failed", "Set failed"], "success": []}'),
('AIX', 'The user changes its own password. From documentation, not yet tried on a device.', '{
  "prompt_ends": "$#", "setup": [],
  "change": [
    {"send": "LC_ALL=C passwd"},
    {"wait": "Old password", "send": "{current}"},
    {"wait": "New password", "send": "{new}"},
    {"wait": "new password again", "send": "{new}"}],
  "reset": [], "save": [], "errors": ["3004-"], "success": []}'),
('FreeBSD', 'Reset as root. From documentation, not yet tried on a device.', '{
  "prompt_ends": "#", "setup": [], "change": [],
  "reset": [
    {"send": "id {username}", "must_show": "uid="},
    {"send": "passwd {username}"},
    {"wait": "New Password", "send": "{new}"},
    {"wait": "Retype New Password", "send": "{new}"}],
  "save": [], "errors": ["Mismatch", "unchanged", "no such user"], "success": []}')
ON CONFLICT DO NOTHING;
