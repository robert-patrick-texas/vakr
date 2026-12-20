-- description: Metadata schema 21: an operator or an admin may cancel a queued rediscovery, so an
--   admin operation may end `cancelled` (DISC-003, API-011, Appendix E.49).
-- destructive: false
-- transactional: true
-- recovery: Rebuilds the operation table in one transaction; on failure nothing changes and the
--   database stays at schema 20. Fix the cause and rerun `vakr db migrate`, or restore the
--   backup `vakr db migrate` took first. Self-update's rollback restores the metadata.db it
--   backed up before the update (E.14).
-- data-volume: Copies the operation table aside and back: at most 11,000 rows (E.32's 1,000
--   active and 10,000 finished). Takes well under a second.
-- test-impact: MIG-002 (every operation keeps its state, result, error and version; `cancelled`
--   can be stored and is final, like every finished state); the operations contract suite runs
--   on this schema.

-- SQLite cannot change a CHECK, and the state column has indexes, so it can't be dropped as 0015
-- and 0017 dropped theirs. No table points at operation, so the rows go aside, the table is made
-- again with the wider CHECK, and the rows come back unchanged, as 0010 did for sites. Dropping
-- the table drops its indexes and its trigger; both come back below.
CREATE TABLE operation_aside_0021 AS SELECT * FROM operation;
DROP TABLE operation;
CREATE TABLE operation (
    id                 BLOB    NOT NULL PRIMARY KEY CHECK (length(id) = 16),
    kind               TEXT    NOT NULL CHECK (kind IN ('rediscovery')),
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
    version            INTEGER NOT NULL CHECK (version >= 1)
) STRICT, WITHOUT ROWID;
INSERT INTO operation SELECT * FROM operation_aside_0021;
DROP TABLE operation_aside_0021;

CREATE INDEX operation_by_state ON operation (state, requested_at, id);
CREATE INDEX operation_by_device ON operation (device_id, requested_at, id);
CREATE INDEX operation_by_time ON operation (requested_at, id);
CREATE INDEX operation_by_finished ON operation (finished_at, id) WHERE finished_at IS NOT NULL;
CREATE UNIQUE INDEX operation_one_active ON operation (device_id, kind)
    WHERE state IN ('queued', 'running');

-- A cancel and a collector's claim both write a queued row with a compare-and-set on `version`,
-- so one of them wins; after that, the row never changes.
CREATE TRIGGER operation_finished_is_final BEFORE UPDATE ON operation
WHEN OLD.state IN ('succeeded', 'failed', 'expired', 'cancelled')
BEGIN SELECT RAISE(ABORT, 'a finished operation never changes'); END;
