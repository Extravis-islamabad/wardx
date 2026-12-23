-- Where people may sign in from. Someone covered by at least one network (by name, built-in
-- role or custom role) reaches PAMX only from the addresses of the networks covering them;
-- someone covered by none reaches it from anywhere.

CREATE TABLE IF NOT EXISTS iam.sign_in_networks (
    id            UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name          VARCHAR(80)  NOT NULL,
    description   TEXT,
    cidrs         TEXT[]       NOT NULL,
    roles         TEXT[]       NOT NULL DEFAULT '{}',
    custom_roles  UUID[]       NOT NULL DEFAULT '{}',
    users         UUID[]       NOT NULL DEFAULT '{}',
    created_by    UUID         REFERENCES iam.users (id),
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_sign_in_networks_cidrs CHECK (cardinality(cidrs) > 0),
    CONSTRAINT ck_sign_in_networks_people
        CHECK (cardinality(roles) + cardinality(custom_roles) + cardinality(users) > 0)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_sign_in_networks_name ON iam.sign_in_networks (LOWER(name));
