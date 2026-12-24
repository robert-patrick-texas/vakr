-- description: Dropped packets (E.57; RATE-007, SNMP-010): the raw ifInDiscards and
--   ifOutDiscards counters of an interface sample, their deltas and their rates, as six new
--   columns of obs_iface_hot; a mark in the partition catalog for each day partition that has
--   them; and the codes of the two rollup metrics.
-- destructive: false
-- transactional: true
-- recovery: Adds seven nullable columns and one table of two rows in one transaction; if it
--   fails, nothing changes and `vakr db migrate` can run again. Stepping back to a release
--   without this schema needs no step: older releases read and write both tables by column
--   name and never see the columns. The drops of the samples still in staging are then lost,
--   because such a release moves them without the columns (E.57 #8).
-- data-volume: DDL and two rows; SQLite adds a nullable column without rewriting rows, so it
--   finishes in milliseconds. Afterwards about 6 more bytes for each interface sample of a
--   port that drops nothing: about 14 MB a day per collector at the MVP workload.
-- test-impact: MIG-001, MIG-002 (a database at schema 5 with rows, migrated twice), the
--   additive check, the older-reader compat test, and the interface codec round trip.
-- compat: additive

-- Additive (E.14): nullable columns on existing tables, and rows only in the table created
-- here. The template of the day partitions stays as it is, because a new one is breaking
-- (E.14 #3). The adapter adds the six columns to a day partition when it creates or next
-- writes one, and sets has_discards in the same transaction (telemetry/discards.py). A
-- partition with no mark lacks them and reads them as NULL: not measured, never zero.
ALTER TABLE obs_iface_hot ADD COLUMN in_discards INTEGER;
ALTER TABLE obs_iface_hot ADD COLUMN out_discards INTEGER;
ALTER TABLE obs_iface_hot ADD COLUMN in_discard_delta INTEGER;
ALTER TABLE obs_iface_hot ADD COLUMN out_discard_delta INTEGER;
ALTER TABLE obs_iface_hot ADD COLUMN in_discard_rate REAL;
ALTER TABLE obs_iface_hot ADD COLUMN out_discard_rate REAL;
ALTER TABLE partition_catalog ADD COLUMN has_discards INTEGER;

-- Codes pinned after 0001, in the form of vocab_code. They stand in a table of their own,
-- because a row in an existing table is breaking (E.14 #2). Append-only, as vocab_code is.
CREATE TABLE vocab_code_added (
    vocab TEXT    NOT NULL,
    value TEXT    NOT NULL,
    code  INTEGER NOT NULL CHECK (code >= 1),
    PRIMARY KEY (vocab, value),
    UNIQUE (vocab, code)
) STRICT, WITHOUT ROWID;

INSERT INTO vocab_code_added (vocab, value, code) VALUES
    ('RollupSlot.roll_iface', 'in_discards', 7), ('RollupSlot.roll_iface', 'out_discards', 8);
