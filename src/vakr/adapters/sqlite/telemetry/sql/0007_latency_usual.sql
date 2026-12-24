-- description: The usual latency of each device (E.60; 12.6, MPOS-008): one row for each device and
--   collector, with the median delay and the median jitter of its last 14 days of 15-minute
--   rollups, so that a page can compare 1,000 devices with their usual figures at once.
-- destructive: false
-- transactional: true
-- recovery: Creates one empty table in one transaction; if it fails, nothing changes and
--   `vakr db migrate` can run again. The table holds only data derived from the rollups, and the
--   collector fills it at its first pass after a start. Stepping back to a release without this
--   schema needs nothing: older releases never read the table.
-- data-volume: DDL only; finishes in milliseconds. Afterwards about 50 bytes for each device and
--   collector: 10 KB at 100 devices and two collectors.
-- test-impact: MIG-001, MIG-002 (a database at schema 5 with rows, migrated twice), the additive
--   check, and the UsualContract suite (memory and SQLite).
-- compat: additive

-- Additive (E.14): one new table. steps counts the 15-minute steps that had a delay; the two
-- figures are NULL, never 0, while there are too few of them (E.60 #2). A device that a collector
-- never pinged has a row with 0 steps, so that a pass does not look for it first each time.
CREATE TABLE latency_usual (
    collector_key INTEGER NOT NULL,
    series_key    INTEGER NOT NULL,
    computed_us   INTEGER NOT NULL,
    steps         INTEGER NOT NULL CHECK (steps >= 0),
    delay_us      REAL,
    jitter_us     REAL,
    PRIMARY KEY (collector_key, series_key)
) STRICT, WITHOUT ROWID;
