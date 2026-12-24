-- Key rotation (Backend/TENANCY_KEYS.md §6): a tenant key may be wrapped again under a new
-- master key. The wrapped bytes change only together with the master key's id; the rest of
-- the guard stays as it was.

CREATE OR REPLACE FUNCTION keystore.guard_tenant_keys() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'keystore.tenant_keys rows are never deleted';
    END IF;
    IF NEW.tenant_id <> OLD.tenant_id OR NEW.purpose <> OLD.purpose
       OR NEW.version <> OLD.version THEN
        RAISE EXCEPTION 'keystore.tenant_keys identity is immutable';
    END IF;
    IF NEW.state <> 'destroyed' AND NEW.wrapped_key IS NULL AND OLD.wrapped_key IS NOT NULL THEN
        RAISE EXCEPTION 'keystore.tenant_keys wrapped key is immutable';
    END IF;
    IF NEW.state <> 'destroyed' AND NEW.kek_id = OLD.kek_id
       AND (NEW.wrapped_key IS DISTINCT FROM OLD.wrapped_key
            OR NEW.wrap_nonce IS DISTINCT FROM OLD.wrap_nonce) THEN
        RAISE EXCEPTION 'keystore.tenant_keys wrapped key is immutable';
    END IF;
    RETURN NEW;
END;
$$;
