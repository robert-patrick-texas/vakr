-- description: Metadata schema 17: an interface may be marked Ignored, the fourth tier, which vakr
--   does not poll (META-011, Appendix E.45 #17).
-- destructive: false
-- transactional: true
-- recovery: Changes the interest_mark column of the interface table in one transaction; on failure
--   nothing changes and the database stays at schema 16. Fix the cause and rerun `vakr db
--   migrate`, or restore the backup `vakr db migrate` took first. Self-update's rollback
--   restores the metadata.db it backed up before the update (E.14).
-- data-volume: Copies the interface marks aside and back, and rewrites the interface table twice.
--   100,000 interfaces take under a second.
-- test-impact: MIG-002 (every interface keeps its mark, its tier and its version; `ignored` can be
--   stored as a mark and not as a keyword's tier); the inventory, API and query tests run on it.

-- SQLite cannot change a CHECK. The mark's column has no index, trigger or foreign key, so it goes
-- aside, is dropped, and comes back with its rows, as 0015 did for the device states (E.44 #8).
-- `keyword_interest` keeps its CHECK: a description keyword never ignores (E.45 #17).
CREATE TABLE interface_marks_0017 (
    id   BLOB NOT NULL PRIMARY KEY,
    mark TEXT
) STRICT, WITHOUT ROWID;
INSERT INTO interface_marks_0017 (id, mark)
SELECT id, interest_mark FROM interface WHERE interest_mark IS NOT NULL;

ALTER TABLE interface DROP COLUMN interest_mark;
ALTER TABLE interface ADD COLUMN interest_mark TEXT
    CHECK (interest_mark IN ('high', 'primary', 'secondary', 'ignored'));

-- `version` is not bumped: no interface changed for a collector.
UPDATE interface SET interest_mark = m.mark
FROM interface_marks_0017 AS m WHERE m.id = interface.id;
DROP TABLE interface_marks_0017;
