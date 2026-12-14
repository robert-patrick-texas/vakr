-- description: Metadata schema 13: the fields of an inventory source (META-016, META-020, META-021,
--   ADR-037 part 2, Appendix E.43): `hid` on regions, sites and devices; a device's host name, FQDN,
--   operator, form, and the two states behind `admin_state`; an interface's circuit_hid, carrier_hid.
-- destructive: false
-- transactional: true
-- recovery: Adds columns and indexes and fills one column in one transaction; on failure nothing
--   changes and the database stays at schema 12. Fix the cause and rerun `vakr db migrate`, or
--   restore the backup `vakr db migrate` took first. Self-update's rollback restores the
--   metadata.db it backed up before the update (E.14).
-- data-volume: Rewrites each device row once. 5,000 devices take under a second.
-- test-impact: MIG-002 (each device's state becomes vakr's own, no version moves); CFG-018 and
--   CFG-020 for the storage; the inventory, API, query and replication tests run on these columns.

-- A HID is hirdir's key, a UUID, stored as vakr's own IDs are. Only a source writes it.
ALTER TABLE region ADD COLUMN hid BLOB CHECK (length(hid) = 16);
ALTER TABLE site ADD COLUMN hid BLOB CHECK (length(hid) = 16);
ALTER TABLE device ADD COLUMN hid BLOB CHECK (length(hid) = 16);
CREATE UNIQUE INDEX region_by_hid ON region (hid) WHERE hid IS NOT NULL AND retired = 0;
CREATE UNIQUE INDEX site_by_hid ON site (hid) WHERE hid IS NOT NULL AND retired = 0;
CREATE UNIQUE INDEX device_by_hid ON device (hid)
    WHERE hid IS NOT NULL AND admin_state <> 'retired';

ALTER TABLE device ADD COLUMN hostname TEXT;
ALTER TABLE device ADD COLUMN fqdn TEXT;
ALTER TABLE device ADD COLUMN operator_hid BLOB CHECK (length(operator_hid) = 16);
ALTER TABLE device ADD COLUMN operator TEXT;
ALTER TABLE device ADD COLUMN form TEXT
    CHECK (form IN ('single', 'stack', 'cluster', 'cluster_member'));

-- `admin_state` keeps the state that counts, worked out at each write: the stricter of these two
-- (E.43, decision 21). Until now vakr alone set it, so it becomes vakr's own. `version` is not
-- bumped: an upgrade must not make every collector re-plan.
ALTER TABLE device ADD COLUMN own_admin_state TEXT NOT NULL DEFAULT 'enabled'
    CHECK (own_admin_state IN ('enabled', 'maintenance', 'disabled', 'retired'));
ALTER TABLE device ADD COLUMN source_admin_state TEXT
    CHECK (source_admin_state IN ('enabled', 'maintenance', 'disabled', 'retired'));
UPDATE device SET own_admin_state = admin_state;

-- Both ends of a circuit may be in vakr, so its key may repeat.
ALTER TABLE interface ADD COLUMN circuit_hid BLOB CHECK (length(circuit_hid) = 16);
ALTER TABLE interface ADD COLUMN carrier_hid BLOB CHECK (length(carrier_hid) = 16);
