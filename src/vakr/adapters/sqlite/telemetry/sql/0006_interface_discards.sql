-- description: A stand-in for telemetry schema 6 on this branch. The file with this name of the
--   lane that reads dropped packets (E.57) takes its place when the branches are joined.
-- destructive: false
-- transactional: true
-- recovery: Adds one empty table; if it fails, nothing changes and `vakr db migrate` can run again.
-- data-volume: DDL only.
-- test-impact: None of its own; schema 7 needs a schema 6 before it.
-- compat: additive

CREATE TABLE vocab_code_added (
    vocab TEXT    NOT NULL,
    value TEXT    NOT NULL,
    code  INTEGER NOT NULL CHECK (code >= 1),
    PRIMARY KEY (vocab, value),
    UNIQUE (vocab, code)
) STRICT, WITHOUT ROWID;
