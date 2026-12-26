-- description: The newest sample of each port (E.69; UI-004, UI-006, DASH-010, 12.9): an index of
--   the staged interface samples by port, one row for each port and collector with the time and
--   the ID of its newest sample, its two rates and its last traffic, and marks that say up to
--   which write the rows are right.
-- destructive: false
-- transactional: true
-- recovery: Creates one index and two empty tables in one transaction; if it fails, nothing
--   changes and `vakr db migrate` can run again. The rows are derived from the samples: the
--   collector builds them at each start, and until then a read takes the samples. Stepping back
--   to a release without this schema needs nothing: SQLite keeps the index right for it, and the
--   marks tell this release that samples came which the rows do not know.
-- data-volume: The index covers the samples in staging, about 17 minutes of them: about 1 s at
--   78,000 interfaces and two collectors. Afterwards about 70 bytes for each port and collector:
--   0.2 MB at 1,600 interfaces and two collectors, 11 MB at 78,000.
-- test-impact: MIG-001, MIG-002 (a database at schema 7 with rows, migrated twice), the additive
--   check, the older-reader compat test, and the plans of the queries that use the index.
-- compat: additive

-- Additive (E.14): an index that is not unique, and two new tables. Staging is clustered on time,
-- so one port was found only by reading all of it.
CREATE INDEX obs_iface_hot_port
    ON obs_iface_hot (series_key, collector_key, ts_us, observation_uuid);

-- One row for each port that has a sample of a poll that was made. The newest sample is the one
-- with the largest (ts_us, observation_uuid) (DB-005). A rate that is missing is NULL, never 0.
-- traffic_us is the newest time with traffic in any sample, so it can be older than ts_us, and
-- is NULL when no sample has any.
CREATE TABLE port_newest (
    collector_key    INTEGER NOT NULL,
    series_key       INTEGER NOT NULL,
    ts_us            INTEGER NOT NULL,
    observation_uuid BLOB    NOT NULL CHECK (length(observation_uuid) = 16),
    in_bps           REAL,
    out_bps          REAL,
    traffic_us       INTEGER,
    PRIMARY KEY (collector_key, series_key)
) STRICT, WITHOUT ROWID;

-- What the store looked like after the last write that kept port_newest right: the staging
-- boundary, the last number of the replication log, and the cursor of each partner with the time
-- when it was set. Every write of samples and every move changes one of them in its own
-- transaction, also by a release that does not know these tables. With another value here, or
-- none, the rows are not used.
CREATE TABLE port_newest_mark (
    name  TEXT    NOT NULL PRIMARY KEY,
    value INTEGER NOT NULL
) STRICT, WITHOUT ROWID;
