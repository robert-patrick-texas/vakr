-- description: Metadata schema 11: the circuit fields vakr shares with hirdir (META-007, ADR-037,
--   Appendix E.41): an interface's enterprise_circuit_id, circuit_type, port_bps, down_bps, up_bps.
-- destructive: false
-- transactional: true
-- recovery: Adds five columns and fills two of them in one transaction; on failure nothing
--   changes and the database stays at schema 10. Fix the cause and rerun `vakr db migrate`, or
--   restore the backup `vakr db migrate` took first. Self-update's rollback restores the
--   metadata.db it backed up before the update (E.14).
-- data-volume: Rewrites the interface rows that have a contracted rate, once. 100,000
--   interfaces take under a second.
-- test-impact: MIG-002 (a contracted rate becomes both rates, rounded half up to 0.01 Mb/s);
--   CFG-014; the inventory, API and capacity tests run on these fields.

-- `version` is not bumped: the change counter must not make every collector re-plan because
-- of an upgrade, and the collector does not read these fields (E.41 decision 14).
ALTER TABLE interface ADD COLUMN enterprise_circuit_id TEXT;
ALTER TABLE interface ADD COLUMN circuit_type TEXT;
ALTER TABLE interface ADD COLUMN port_bps INTEGER;
ALTER TABLE interface ADD COLUMN down_bps INTEGER;
ALTER TABLE interface ADD COLUMN up_bps INTEGER;

-- The contracted rate becomes both rates (E.41 decision 17): half up to 0.01 Mb/s (10,000
-- bit/s), at least that, and at most 10 Tb/s. The cap comes first, so that adding the half
-- cannot overflow 64 bits.
UPDATE interface SET
    down_bps = max(10000, (min(contracted_bps, 10000000000000) + 5000) / 10000 * 10000),
    up_bps = max(10000, (min(contracted_bps, 10000000000000) + 5000) / 10000 * 10000)
WHERE contracted_bps IS NOT NULL;

-- `contracted_bps` stays, and nothing reads or writes it any more. It holds the exact rate from
-- before the rounding, so this migration removes nothing (MIG-005). A later release may drop it.
