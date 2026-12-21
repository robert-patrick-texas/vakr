-- description: Metadata schema 23: the tier that the collector's policy rules give each interface
--   (META-012, Appendix E.52). The pages then count a rule after a mark and a keyword.
-- destructive: false
-- transactional: true
-- recovery: Adds one column in one transaction; on failure nothing changes and the database stays at
--   schema 22. Fix the cause and rerun `vakr db migrate`, or restore the backup `vakr db migrate`
--   took first. Self-update's rollback restores the metadata.db it backed up before the update (E.14).
-- data-volume: Adds one empty column. No row is rewritten. The collector on the primary fills it at
--   its next plan of each device.
-- test-impact: MIG-002 (every interface keeps its row and its version; a second run changes
--   nothing); META-012's tier tests in the interface contract suite.

-- NULL: no rule gives a tier. A rule never ignores an interface (E.48 #20), so 'ignored' is refused.
ALTER TABLE interface ADD COLUMN rule_interest TEXT
    CHECK (rule_interest IN ('high', 'primary', 'secondary'));
