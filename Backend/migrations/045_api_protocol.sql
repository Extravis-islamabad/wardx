-- Cloud accounts (AWS, Google Cloud) are targets reached through the provider's own API.
ALTER TABLE inventory.targets DROP CONSTRAINT IF EXISTS targets_protocol_check;
ALTER TABLE inventory.targets ADD CONSTRAINT targets_protocol_check
    CHECK (protocol IN ('ssh', 'telnet', 'rdp', 'vnc', 'https', 'db', 'ldaps', 'api'));
