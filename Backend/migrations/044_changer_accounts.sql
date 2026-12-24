-- Written password changers can list a system's accounts for discovery (DISCOVERY.md).
-- The two starting scripts whose systems show one user per line get that part, unless an
-- administrator gave them one.

UPDATE inventory.password_changers
SET script = script || '{"accounts": {"send": "show running-config section username",
    "line": "username {username} ", "admin": "privilege 15"}}'::jsonb
WHERE name = 'Arista EOS' AND NOT script ? 'accounts';

UPDATE inventory.password_changers
SET script = script || '{"accounts": {"send": "tmsh -q list auth user one-line",
    "line": "auth user {username} {", "admin": "role admin"}}'::jsonb
WHERE name = 'F5 BIG-IP (bash)' AND NOT script ? 'accounts';
