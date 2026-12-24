-- Signing in through a company's own identity provider (OpenID Connect, SAML 2.0), and one-time
-- passwords for the SSH gateway, which such people need because PAMX knows no password of theirs.

ALTER TABLE iam.users DROP CONSTRAINT IF EXISTS ck_users_auth_source;
ALTER TABLE iam.users ADD CONSTRAINT ck_users_auth_source
    CHECK (auth_source IN ('local', 'ldap', 'sso'));

CREATE TABLE IF NOT EXISTS iam.sso_providers (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(80)  NOT NULL,
    kind            VARCHAR(10)  NOT NULL CHECK (kind IN ('oidc', 'saml')),
    enabled         BOOLEAN      NOT NULL DEFAULT TRUE,
    -- The console's own address: where the provider sends people back to.
    console_url     VARCHAR(500) NOT NULL,
    -- OIDC: the issuer. SAML: the provider's entity ID.
    issuer          VARCHAR(500) NOT NULL,
    -- OIDC only. The client secret is sealed in the vault.
    client_id       VARCHAR(255),
    secret_version  INTEGER      NOT NULL DEFAULT 0,
    scopes          VARCHAR(300) NOT NULL DEFAULT 'openid profile email',
    ca_pem          TEXT,
    -- SAML only.
    sign_in_url     VARCHAR(1000),
    certificates    TEXT,
    -- Which claim or attribute holds what. SAML: an empty user name means the NameID.
    claim_username  VARCHAR(200) NOT NULL DEFAULT '',
    claim_email     VARCHAR(200) NOT NULL DEFAULT '',
    claim_name      VARCHAR(200) NOT NULL DEFAULT '',
    claim_groups    VARCHAR(200) NOT NULL DEFAULT '',
    role_mappings   JSONB        NOT NULL DEFAULT '[]',
    -- NULL: whoever is in none of the groups cannot sign in.
    default_role    VARCHAR(20),
    -- Someone who already has a PAMX account of the same name keeps it.
    link_existing   BOOLEAN      NOT NULL DEFAULT FALSE,
    -- The provider asks for a second factor, so PAMX does not.
    mfa_done        BOOLEAN      NOT NULL DEFAULT FALSE,
    session_hours   INTEGER      NOT NULL DEFAULT 12 CHECK (session_hours BETWEEN 1 AND 168),
    last_problem    TEXT,
    last_problem_at TIMESTAMPTZ,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_sso_providers_name ON iam.sso_providers (LOWER(name));

-- Who is who: the provider's lasting identifier of a person, never their name.
CREATE TABLE IF NOT EXISTS iam.sso_links (
    provider_id  UUID         NOT NULL REFERENCES iam.sso_providers (id) ON DELETE CASCADE,
    subject      VARCHAR(500) NOT NULL,
    user_id      UUID         NOT NULL REFERENCES iam.users (id) ON DELETE CASCADE,
    created_at   TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    PRIMARY KEY (provider_id, subject)
);
CREATE INDEX IF NOT EXISTS ix_sso_links_user ON iam.sso_links (user_id);

-- One sign-in, from "Sign in with ..." until the console has its tokens. Minutes only.
CREATE TABLE IF NOT EXISTS iam.sso_sign_ins (
    id           UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    provider_id  UUID         NOT NULL REFERENCES iam.sso_providers (id) ON DELETE CASCADE,
    state_hash   CHAR(64)     NOT NULL UNIQUE,
    -- Proves that the browser that finishes is the one that began.
    challenge    VARCHAR(100) NOT NULL,
    -- OIDC's nonce, or the ID of SAML's request.
    nonce        VARCHAR(100) NOT NULL,
    code_verifier VARCHAR(100),
    source_ip    VARCHAR(64),
    expires_at   TIMESTAMPTZ  NOT NULL,
    returned_at  TIMESTAMPTZ,
    code_hash    CHAR(64)     UNIQUE,
    user_id      UUID         REFERENCES iam.users (id) ON DELETE CASCADE,
    problem      TEXT
);
CREATE INDEX IF NOT EXISTS ix_sso_sign_ins_expires ON iam.sso_sign_ins (expires_at);

CREATE TABLE IF NOT EXISTS iam.gateway_passwords (
    password_hash CHAR(64)    PRIMARY KEY,
    user_id       UUID        NOT NULL REFERENCES iam.users (id) ON DELETE CASCADE,
    source_ip     VARCHAR(64),
    expires_at    TIMESTAMPTZ NOT NULL
);
