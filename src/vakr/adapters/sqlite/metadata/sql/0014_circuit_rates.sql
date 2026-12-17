-- description: Metadata schema 14: a blank rate takes the circuit's port speed (META-007, RATE-008,
--   Appendix E.41 #12 and #18). Where only one of down_bps and up_bps is set, the other gets
--   the same value, so that utilization stays as it was.
-- destructive: false
-- transactional: true
-- recovery: Changes the rows in one transaction; on failure nothing changes and the database
--   stays at schema 13. Fix the cause and rerun `vakr db migrate`, or restore the backup
--   `vakr db migrate` took first. Self-update's rollback restores the metadata.db it backed up
--   before the update (E.14).
-- data-volume: Rewrites the interface rows with one rate alone, once. 100,000 interfaces take
--   under a second.
-- test-impact: MIG-002 (one rate is copied to the blank direction; two rates, or none, stay;
--   no version moves).

-- Until now one rate alone counted in both directions. Now a blank rate takes the port speed,
-- so the blank one gets the rate that counted for it. A row with both rates or none stays.
-- `version` is not bumped: an upgrade must not make every collector re-plan, and the collector
-- does not read these fields (E.41 decision 14).
UPDATE interface SET down_bps = coalesce(down_bps, up_bps), up_bps = coalesce(up_bps, down_bps)
WHERE (down_bps IS NULL) <> (up_bps IS NULL);
