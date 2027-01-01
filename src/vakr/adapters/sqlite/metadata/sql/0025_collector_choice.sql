-- description: Metadata schema 25: for each device what a person chose for each collector, On, Ping
--   only or Off; a second kind of admin operation, the check on demand, with the collector that
--   shall run it and the answers; when a person retired a collector, and what a new device gets
--   from it (MPOS-009, MPOS-011 to MPOS-013, ADR-042, Appendix E.83, E.89, E.90).
-- destructive: false
-- transactional: true
-- recovery: Adds three columns and rebuilds the operation table in one transaction; on failure
--   nothing changes and the database stays at schema 24. Fix the cause and rerun
--   `vakr db migrate`, or restore the backup `vakr db migrate` took first. Self-update's rollback
--   restores the metadata.db it backed up before the update (E.14). Choices made since are then
--   lost, a collector retired since is in use again, and one added since is gone. Tokens made since
--   are gone, and those revoked since are in force again: revoke them anew.
-- data-volume: Adds a column to the device table and two to the collector table; no row of them is
--   rewritten. Copies the operation table aside and back: at most 11,000 rows (E.32). Takes well
--   under a second.
-- test-impact: MIG-002 (every device, collector and operation keeps its values and its version; a
--   second run changes nothing; a finished operation stays final); the contract suites of devices,
--   of collectors and of operations; MPOS-003 for the copy of the columns to the peer.

-- A JSON list of {collector, mode, since, before}; `before` has the modes before this one, each
-- with its time. NULL for none, which is On at every collector. It is a column and no table of its
-- own: no query reads inside it, a list of devices costs no read more, and it moves the device's
-- version and travels to the peer with its device, as declared_members (0018) does. `collector` is
-- the collector's own ID, so a change of the roles swaps nothing.
-- `version` is not bumped here: no device changed for a collector.
ALTER TABLE device ADD COLUMN collector_choices TEXT
    CHECK (collector_choices IS NULL OR json_type(collector_choices) = 'array');

-- When a person retired the collector, in microseconds since 1970 (UTC); NULL for one in use. A
-- retired collector keeps its row, its ID and its history, and `enabled` is 0, so every list leaves
-- it out.
ALTER TABLE collector ADD COLUMN retired_at INTEGER
    CHECK (retired_at IS NULL OR enabled = 0);

-- What the collector does with a device that is added later and says nothing of it. The device
-- stores that as its own choice when it is added, so no query reads this column for a device.
ALTER TABLE collector ADD COLUMN starts TEXT NOT NULL DEFAULT 'on'
    CHECK (starts IN ('on', 'ping', 'off'));

-- SQLite cannot change a CHECK, so the table is made again, as 0021 did: the rows go aside and come
-- back unchanged. Dropping the table drops its indexes and its trigger; all come back below.
CREATE TABLE operation_aside_0025 AS SELECT * FROM operation;
DROP TABLE operation;
CREATE TABLE operation (
    id                 BLOB    NOT NULL PRIMARY KEY CHECK (length(id) = 16),
    kind               TEXT    NOT NULL CHECK (kind IN ('rediscovery', 'check')),
    device_id          BLOB    NOT NULL REFERENCES device (id),
    state              TEXT    NOT NULL
        CHECK (state IN ('queued', 'running', 'succeeded', 'failed', 'expired', 'cancelled')),
    requested_by       TEXT    NOT NULL,
    requested_at       INTEGER NOT NULL,
    started_at         INTEGER,
    finished_at        INTEGER,
    collector_id       BLOB    REFERENCES collector (id),
    interfaces         INTEGER,
    new_interfaces     INTEGER,
    renumbered         INTEGER,
    missing            INTEGER,
    reviews_opened     INTEGER,
    capability_changes INTEGER,
    partial            INTEGER CHECK (partial IN (0, 1)),
    duration_ms        INTEGER,
    error              TEXT    CHECK (length(error) <= 500),
    version            INTEGER NOT NULL CHECK (version >= 1),
    -- The collector that shall do the work; NULL for every one, or for the one that claims it.
    target_id          BLOB    REFERENCES collector (id),
    -- A JSON list with the answer of each collector that was asked; only a finished check has it.
    answer             TEXT    CHECK (answer IS NULL OR json_type(answer) = 'array')
) STRICT, WITHOUT ROWID;
INSERT INTO operation SELECT *, NULL, NULL FROM operation_aside_0025;
DROP TABLE operation_aside_0025;

CREATE INDEX operation_by_state ON operation (state, requested_at, id);
CREATE INDEX operation_by_device ON operation (device_id, requested_at, id);
CREATE INDEX operation_by_time ON operation (requested_at, id);
-- The overview reads the rediscoveries alone, which can be far behind many checks.
CREATE INDEX operation_by_kind ON operation (kind, requested_at, id);
CREATE INDEX operation_by_finished ON operation (finished_at, id) WHERE finished_at IS NOT NULL;
-- One active operation of a kind for each device and target. People may ask for a check of one
-- device on both nodes at once. Each node then asks the other for its part, which must not wait for
-- the check that waits for it.
CREATE UNIQUE INDEX operation_one_active ON operation (device_id, kind, ifnull(target_id, x''))
    WHERE state IN ('queued', 'running');

CREATE TRIGGER operation_finished_is_final BEFORE UPDATE ON operation
WHEN OLD.state IN ('succeeded', 'failed', 'expired', 'cancelled')
BEGIN SELECT RAISE(ABORT, 'a finished operation never changes'); END;
