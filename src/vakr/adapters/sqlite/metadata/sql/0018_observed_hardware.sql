-- description: Metadata schema 18: what a device reports of its hardware, and what hirdir declares
--   of it (ADR-038 phase 1a, Appendix E.46). One store for the values of object sets: the current
--   values, the last read of each set, and a bounded history of changes. hirdir's declared hardware
--   (vendor, PID, model name, catalog entry, kind, type, function, serial number) and a stack's
--   expected and declared members are columns of the device.
-- destructive: false
-- transactional: true
-- recovery: Adds columns, tables and an index in one transaction; on failure nothing changes and the
--   database stays at schema 17. Fix the cause and rerun `vakr db migrate`, or restore the backup
--   `vakr db migrate` took first. Self-update's rollback restores the metadata.db it backed up
--   before the update (E.14).
-- data-volume: Adds ten empty columns to the device table and three empty tables. No row is
--   rewritten; 5,000 devices take under a second.
-- test-impact: MIG-002 (every device keeps its row and its version; a second run changes nothing);
--   META-001 and DISC-008 for the store; MPOS-003 for the copy to the peer.

-- What hirdir declares: read-only in vakr, written only by a pull (ADR-038). `version` is not
-- bumped: no device changed for a collector.
ALTER TABLE device ADD COLUMN declared_vendor TEXT;
ALTER TABLE device ADD COLUMN declared_pid TEXT;
ALTER TABLE device ADD COLUMN declared_model_name TEXT;
ALTER TABLE device ADD COLUMN catalog_entry_hid BLOB CHECK (length(catalog_entry_hid) = 16);
ALTER TABLE device ADD COLUMN declared_kind TEXT;
ALTER TABLE device ADD COLUMN declared_type TEXT;
ALTER TABLE device ADD COLUMN declared_function TEXT;
ALTER TABLE device ADD COLUMN declared_serial_number TEXT;
ALTER TABLE device ADD COLUMN expected_members INTEGER
    CHECK (expected_members BETWEEN 1 AND 100);
-- A JSON list of {hid, position, role, serial_number, pid, name}; NULL for none. No query reads
-- inside it, and it travels with its device (E.46).
ALTER TABLE device ADD COLUMN declared_members TEXT
    CHECK (declared_members IS NULL OR json_type(declared_members) = 'array');

-- The last read of each set on each device. `unsupported` and `failed` list object names,
-- separated by spaces; '' lists none. Object names hold no space (E.46). `read_at` is when the
-- read began, and `poll_address` and `hid` are the device's then: the report to hirdir counts a
-- read only while both still match the device (E.46 #39, #59). NULL is not known: no count.
CREATE TABLE inventory_read (
    device_id    BLOB    NOT NULL REFERENCES device (id),
    set_name     TEXT    NOT NULL CHECK (length(set_name) BETWEEN 1 AND 64),
    read_at      INTEGER NOT NULL,
    outcome      TEXT    NOT NULL
        CHECK (outcome IN ('complete', 'partial', 'unsupported', 'failed')),
    unsupported  TEXT    NOT NULL DEFAULT '',
    failed       TEXT    NOT NULL DEFAULT '',
    poll_address TEXT    CHECK (length(poll_address) BETWEEN 1 AND 253),
    hid          BLOB    CHECK (length(hid) = 16),
    PRIMARY KEY (device_id, set_name)
) STRICT, WITHOUT ROWID;

-- One current value: the row index is the OID suffix after the object's OID, '0' for a scalar.
-- `since` is when it was first read as it is: an unchanged read writes nothing here.
CREATE TABLE inventory_value (
    device_id   BLOB    NOT NULL REFERENCES device (id),
    set_name    TEXT    NOT NULL,
    object_name TEXT    NOT NULL,
    row_index   TEXT    NOT NULL CHECK (length(row_index) BETWEEN 1 AND 256),
    value       TEXT    NOT NULL CHECK (length(value) <= 1024),
    since       INTEGER NOT NULL,
    PRIMARY KEY (device_id, set_name, object_name, row_index),
    FOREIGN KEY (device_id, set_name) REFERENCES inventory_read (device_id, set_name)
) STRICT, WITHOUT ROWID;

-- The history: one row for each value that changed, appeared (old_value NULL) or went (new_value
-- NULL). The store keeps the newest 200 of each device (E.46) and prunes the rest as it writes, so
-- it has no append-only guard as identity_history has.
CREATE TABLE inventory_change (
    id          BLOB    NOT NULL PRIMARY KEY CHECK (length(id) = 16),
    device_id   BLOB    NOT NULL REFERENCES device (id),
    set_name    TEXT    NOT NULL,
    object_name TEXT    NOT NULL,
    row_index   TEXT    NOT NULL,
    old_value   TEXT,
    new_value   TEXT,
    source      TEXT    NOT NULL,
    changed_at  INTEGER NOT NULL,
    CHECK (old_value IS NOT new_value)
) STRICT, WITHOUT ROWID;
CREATE INDEX inventory_change_by_device ON inventory_change (device_id, changed_at, id);
