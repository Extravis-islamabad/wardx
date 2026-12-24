-- Sites (docs/phase1/SITES.md): networks PAMX is not on. An engine there, an OpenSSH client
-- that dials in to the gateway with its own key, leads to the targets of the site.

CREATE TABLE IF NOT EXISTS inventory.sites (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name           VARCHAR(120) NOT NULL,
    description    TEXT,
    is_active      BOOLEAN      NOT NULL DEFAULT TRUE,
    -- Set when an alert said that no engine is connected; cleared when one is back.
    offline_since  TIMESTAMPTZ,
    created_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_sites_name ON inventory.sites (LOWER(name));

CREATE TABLE IF NOT EXISTS inventory.site_engines (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    site_id         UUID         NOT NULL REFERENCES inventory.sites (id) ON DELETE CASCADE,
    name            VARCHAR(120) NOT NULL,
    public_key      TEXT         NOT NULL,
    fingerprint     VARCHAR(128) NOT NULL UNIQUE,
    connected_at    TIMESTAMPTZ,
    last_seen_at    TIMESTAMPTZ,
    remote_address  VARCHAR(64),
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_site_engines_site ON inventory.site_engines (site_id);

-- NULL: PAMX reaches it directly.
ALTER TABLE inventory.targets ADD COLUMN IF NOT EXISTS site_id UUID REFERENCES inventory.sites (id);
CREATE INDEX IF NOT EXISTS ix_targets_site ON inventory.targets (site_id) WHERE site_id IS NOT NULL;
ALTER TABLE discovery.sources ADD COLUMN IF NOT EXISTS site_id UUID REFERENCES inventory.sites (id);

-- What an engine has to know the gateway by.
ALTER TABLE ha.gateway_nodes ADD COLUMN IF NOT EXISTS host_key TEXT;
