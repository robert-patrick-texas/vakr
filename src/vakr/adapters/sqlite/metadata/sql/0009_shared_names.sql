-- description: Metadata schema 9: the field names vakr shares with hirdir (META-006, META-007,
--   ADR-037, Appendix E.41): a site's time_zone, an interface's carrier and carrier_circuit_id.
-- destructive: false
-- transactional: true
-- recovery: Renames three columns in one transaction; on failure nothing changes and the
--   database stays at schema 8. Fix the cause and rerun `vakr db migrate`, or restore the
--   backup `vakr db migrate` took first. Self-update's rollback restores the metadata.db it
--   backed up before the update, at schema 8 (E.14).
-- data-volume: Changes the schema text only; SQLite rewrites no row. Finishes in milliseconds.
-- test-impact: MIG-002 (schema 8 upgrades with every value under its new name); the
--   inventory, dashboard and API tests run on these names.

-- `version` is not bumped: the change counter must not make every collector re-plan because
-- of an upgrade. Stored dashboards hold the old name inside their JSON; they are upgraded
-- when read (DASH-007), because a peer stores them exactly as the primary wrote them.
ALTER TABLE site RENAME COLUMN timezone TO time_zone;
ALTER TABLE interface RENAME COLUMN provider TO carrier;
ALTER TABLE interface RENAME COLUMN circuit_id TO carrier_circuit_id;
