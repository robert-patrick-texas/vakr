-- description: Metadata schema 16: a device's state has two layers (blueprint 7.5, ADR-040, Appendix
--   E.45). vakr's own state is a running status that a person sets on any device. The state that
--   ``inventory.toml`` gives moves to the source layer, beside hirdir's, and that layer may hold ``ping``.
-- destructive: false
-- transactional: true
-- recovery: Changes the two state columns of the device table in one transaction; on failure
--   nothing changes and the database stays at schema 15. Fix the cause and rerun ``vakr db
--   migrate``, or restore the backup ``vakr db migrate`` took first. Self-update's rollback
--   restores the metadata.db it backed up before the update (E.14).
-- data-volume: Copies the device states aside and back, and rewrites the device table twice.
--   5,000 devices take under a second.
-- test-impact: MIG-002 (a device that the file manages keeps the state that counts, now in the
--   source layer, with vakr's own state Active; every other device keeps both states and its
--   version; the source layer takes ``ping``); the inventory, API and query tests run on it.

-- The same steps as 0015: SQLite cannot change a CHECK, and the state columns have no index,
-- trigger or foreign key, so they go aside, are dropped, and come back in the same order.
CREATE TABLE device_states_0016 (
    id     BLOB NOT NULL PRIMARY KEY,
    own    TEXT NOT NULL,
    source TEXT,
    file   INTEGER NOT NULL
) STRICT, WITHOUT ROWID;
INSERT INTO device_states_0016 (id, own, source, file)
SELECT id, own_admin_state, source_admin_state,
       managed_by_kind = 'file' AND managed_by_source = 'inventory.toml'
FROM device;

ALTER TABLE device DROP COLUMN own_admin_state;
ALTER TABLE device DROP COLUMN source_admin_state;
ALTER TABLE device ADD COLUMN own_admin_state TEXT NOT NULL DEFAULT 'enabled'
    CHECK (own_admin_state IN ('enabled', 'maintenance', 'ping', 'disabled', 'retired'));
ALTER TABLE device ADD COLUMN source_admin_state TEXT
    CHECK (source_admin_state IN ('enabled', 'maintenance', 'ping', 'disabled', 'retired'));

-- A device that the file manages: the file's state moves to the source layer, and vakr's own
-- becomes Active. Active is the mildest state, so the state that counts (``admin_state``) stays the
-- same, and ``version`` is not bumped: no device changed for a collector.
UPDATE device
SET own_admin_state = CASE WHEN s.file THEN 'enabled' ELSE s.own END,
    source_admin_state = CASE WHEN s.file THEN s.own ELSE s.source END
FROM device_states_0016 AS s WHERE s.id = device.id;
DROP TABLE device_states_0016;
