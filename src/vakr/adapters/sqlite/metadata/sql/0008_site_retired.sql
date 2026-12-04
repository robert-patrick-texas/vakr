-- description: Metadata schema 8: a site can be retired, the soft delete of a site an admin
--   removes in the web UI or the API (META-006, META-009, Appendix E.37).
-- destructive: false
-- transactional: true
-- recovery: Adds one column with a default in one transaction; on failure nothing changes
--   and the database stays at schema 7. Fix the cause and rerun `vakr db migrate`, or
--   restore the backup `vakr db migrate` took first. Self-update's rollback restores the
--   metadata.db it backed up before the update, at schema 7 (E.14).
-- data-volume: Adds a constant default; SQLite rewrites no row. Finishes in milliseconds.
-- test-impact: MIG-002 (schema 7 upgrades with data intact, every site not retired);
--   the site edit tests in tests/unit/inventory/test_site_edits.py run on this schema.

-- Sites are never deleted (0001's site_never_deleted trigger, META-009), so removing one sets
-- this flag. A retired site keeps its name, which stays unique, and no device may name it.
-- Every site stored before this schema is in use, so the default is 0. `version` is not
-- bumped: the change counter must not make every collector re-plan because of an upgrade.
ALTER TABLE site ADD COLUMN retired INTEGER NOT NULL DEFAULT 0 CHECK (retired IN (0, 1));
