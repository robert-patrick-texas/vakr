-- description: Metadata schema 19: vakr's copy of the model catalog, from hirdir's bundle (contract
--   1.2.0, D-21) or from catalog.toml where there is no hirdir (ADR-038 phase 1b, Appendix E.47).
--   Two tables: the vendors and the models. The peer copies both.
-- destructive: false
-- transactional: true
-- recovery: Adds two tables in one transaction; on failure nothing changes and the database stays at
--   schema 18. Fix the cause and rerun `vakr db migrate`, or restore the backup `vakr db migrate`
--   took first. Self-update's rollback restores the metadata.db it backed up before the update (E.14).
-- data-volume: Adds two empty tables. No row is rewritten.
-- test-impact: MIG-002 (every device keeps its row and its version; a second run changes nothing);
--   META-016 for the copy; MPOS-003 for the copy to the peer.

-- aliases is a JSON list of text; [] for none.
CREATE TABLE catalog_vendor (
    hid               BLOB    NOT NULL PRIMARY KEY CHECK (length(hid) = 16),
    name              TEXT    NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
    aliases           TEXT    NOT NULL CHECK (json_type(aliases) = 'array'),
    enterprise_number INTEGER CHECK (enterprise_number >= 0)
) STRICT, WITHOUT ROWID;

-- pid_aliases and sys_object_ids are JSON lists of text; [] for none. No query reads inside them:
-- vakr recognizes a model in Python, from the whole catalog (E.47).
CREATE TABLE catalog_entry (
    hid            BLOB NOT NULL PRIMARY KEY CHECK (length(hid) = 16),
    vendor_hid     BLOB NOT NULL REFERENCES catalog_vendor (hid),
    pid            TEXT NOT NULL CHECK (length(pid) BETWEEN 1 AND 100),
    pid_aliases    TEXT NOT NULL CHECK (json_type(pid_aliases) = 'array'),
    model_name     TEXT CHECK (length(model_name) <= 200),
    kind           TEXT CHECK (length(kind) <= 100),
    type           TEXT CHECK (length(type) <= 100),
    function       TEXT CHECK (length(function) <= 100),
    sys_object_ids TEXT NOT NULL CHECK (json_type(sys_object_ids) = 'array')
) STRICT, WITHOUT ROWID;
