-- description: Metadata schema 15: vakr's own state of a device may be `ping`: ICMP only, while SNMP
--   polling and discovery stop (blueprint 7.5, Appendix E.44). hirdir's state keeps its four values.
-- destructive: false
-- transactional: true
-- recovery: Changes the two state columns of the device table in one transaction; on failure
--   nothing changes and the database stays at schema 14. Fix the cause and rerun `vakr db
--   migrate`, or restore the backup `vakr db migrate` took first. Self-update's rollback
--   restores the metadata.db it backed up before the update (E.14).
-- data-volume: Copies the device states aside and back, and rewrites the device table twice.
--   5,000 devices take under a second.
-- test-impact: MIG-002 (every device keeps its states and its version; `ping` can be stored in
--   vakr's own state and not in hirdir's); the inventory, API and query tests run on it.

-- SQLite cannot change a CHECK. It can drop a column whose CHECK is the column's own, and the
-- columns of a state have no index, trigger or foreign key. So the two state columns go aside,
-- are dropped, and come back in the same order with their rows: only the CHECK of vakr's own
-- state changes. A rebuild of the whole table, as 0010 did for sites, would have to make the
-- device table's indexes, trigger and foreign keys again (E.44 #8).
CREATE TABLE device_states_0015 (
    id     BLOB NOT NULL PRIMARY KEY,
    own    TEXT NOT NULL,
    source TEXT
) STRICT, WITHOUT ROWID;
INSERT INTO device_states_0015 (id, own, source)
SELECT id, own_admin_state, source_admin_state FROM device;

ALTER TABLE device DROP COLUMN own_admin_state;
ALTER TABLE device DROP COLUMN source_admin_state;
ALTER TABLE device ADD COLUMN own_admin_state TEXT NOT NULL DEFAULT 'enabled'
    CHECK (own_admin_state IN ('enabled', 'maintenance', 'ping', 'disabled', 'retired'));
ALTER TABLE device ADD COLUMN source_admin_state TEXT
    CHECK (source_admin_state IN ('enabled', 'maintenance', 'disabled', 'retired'));

-- `version` is not bumped: no device changed for a collector.
UPDATE device SET own_admin_state = s.own, source_admin_state = s.source
FROM device_states_0015 AS s WHERE s.id = device.id;
DROP TABLE device_states_0015;
