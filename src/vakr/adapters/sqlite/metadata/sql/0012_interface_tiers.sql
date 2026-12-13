-- description: Metadata schema 12: three tiers of interfaces (META-011, META-012, Appendix E.42):
--   an interface's interest_mark, keyword_interest, keyword_sticky and keyword_wan_circuit, and a
--   stored interest of 'primary' becomes 'high'.
-- destructive: false
-- transactional: true
-- recovery: Adds four columns and changes the marked rows in one transaction; on failure nothing
--   changes and the database stays at schema 11. Fix the cause and rerun `vakr db migrate`, or
--   restore the backup `vakr db migrate` took first. Self-update's rollback restores the
--   metadata.db it backed up before the update (E.14).
-- data-volume: Rewrites the interface rows that were marked primary, once. 100,000 interfaces
--   take under a second.
-- test-impact: MIG-002 (primary becomes high, secondary becomes "not marked", no version moves);
--   the inventory, API, discovery and replication tests run on these columns.

-- `interest` keeps the tier that counts, worked out at each write: the mark, else the keyword's
-- tier, else 'secondary' (E.42 decision 2). It can't hold "not marked", because it is NOT NULL.
ALTER TABLE interface ADD COLUMN interest_mark TEXT
    CHECK (interest_mark IN ('high', 'primary', 'secondary'));
ALTER TABLE interface ADD COLUMN keyword_interest TEXT
    CHECK (keyword_interest IN ('primary', 'secondary'));
ALTER TABLE interface ADD COLUMN keyword_sticky INTEGER NOT NULL DEFAULT 0
    CHECK (keyword_sticky IN (0, 1));
ALTER TABLE interface ADD COLUMN keyword_wan_circuit INTEGER NOT NULL DEFAULT 0
    CHECK (keyword_wan_circuit IN (0, 1));

-- Until now 'primary' was the High priority mark, so it stays High priority (E.42 decision 10).
-- 'secondary' was stored for every interface that nobody marked, so it becomes "not marked".
-- `version` is not bumped: an upgrade must not make every collector re-plan, and the collector
-- does not read these fields. Discovery fills the keyword columns.
UPDATE interface SET interest = 'high', interest_mark = 'high' WHERE interest = 'primary';
