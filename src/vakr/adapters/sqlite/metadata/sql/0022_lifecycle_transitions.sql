-- description: Metadata schema 22: a record of each interface lifecycle transition, with the prior
--   and new state, the reason, the effective time, the source and the administrator (LIFE-006,
--   Appendix E.51). Each interface keeps its newest 100; the peer does not copy them (E.13).
-- destructive: false
-- transactional: true
-- recovery: Adds one table in one transaction; on failure nothing changes and the database stays at
--   schema 21. Fix the cause and rerun `vakr db migrate`, or restore the backup `vakr db migrate`
--   took first. Self-update's rollback restores the metadata.db it backed up before the update (E.14).
-- data-volume: Adds one empty table. No row is rewritten. At most 100 rows per interface later:
--   about 160,000 rows for the MVP's 1,600 interfaces.
-- test-impact: MIG-002 (every interface keeps its row and its version; a second run changes
--   nothing); LIFE-006 and TUI-002 in the lifecycle contract suite.

-- id is a UUIDv7 that the adapter makes: its bytes sort by time, so it orders the transitions of
-- one interface, and no row number leaves the table (DB-007). The adapter deletes all but the
-- newest 100 after each write. device_id is the interface's, so the device list reads each
-- device's newest change with one index seek per device. vakr never deletes an interface or a
-- device (META-009), but a demoted primary's replica may remove rows that the new primary lacks:
-- the transitions go with them, so no foreign key holds the pull back.
CREATE TABLE interface_transition (
    id           BLOB    NOT NULL PRIMARY KEY CHECK (length(id) = 16),
    interface_id BLOB    NOT NULL REFERENCES interface (id) ON DELETE CASCADE,
    device_id    BLOB    NOT NULL REFERENCES device (id) ON DELETE CASCADE,
    prior        TEXT    NOT NULL CHECK (prior IN ('active', 'inactive', 'stale', 'retired')),
    new          TEXT    NOT NULL CHECK (new IN ('active', 'inactive', 'stale', 'retired')),
    reason       TEXT    NOT NULL CHECK (length(reason) BETWEEN 1 AND 40),
    effective_at INTEGER NOT NULL,
    source       TEXT    NOT NULL CHECK (source IN ('stage1', 'discovery', 'timer', 'admin')),
    actor        TEXT    CHECK (length(actor) BETWEEN 1 AND 255)
) STRICT, WITHOUT ROWID;
CREATE INDEX interface_transition_by_interface ON interface_transition (interface_id, id);
CREATE INDEX interface_transition_by_device ON interface_transition (device_id, effective_at);
