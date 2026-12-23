-- The dashboard counts check-outs per week across everyone.
CREATE INDEX IF NOT EXISTS ix_checkouts_started ON access.checkouts (checked_out_at DESC);
