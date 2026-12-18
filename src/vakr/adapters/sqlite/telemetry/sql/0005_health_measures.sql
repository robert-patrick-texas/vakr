-- description: Health report measures (E.45 #37, #38; OBS-001, MVP-ACC-10): the kernel boot
--   ID, the collector's and the host's CPU, and the collector's and the host's memory, as six
--   new columns of obs_health_hot. From this schema on, health reports stay in their staging
--   table, as interface status records do: the day partitions they had keep their rows until
--   retention drops them, and read the new columns as missing.
-- destructive: false
-- transactional: true
-- recovery: Adds six nullable columns in one transaction; if it fails, nothing changes and
--   `vakr db migrate` can run again. Stepping back to a release without this schema needs
--   nothing: older releases read and write the table by column name and never see the columns.
-- data-volume: DDL only; SQLite adds a nullable column without rewriting rows, so it finishes
--   in milliseconds. Afterwards about 40 more bytes for each health report: one a minute per
--   collector, about 2 MB per node at 30 days.
-- test-impact: MIG-001, MIG-002 (a database at schema 4 with rows, migrated twice), the
--   additive check, the older-reader compat test, and the health codec round trip.
-- compat: additive

-- Additive (E.14): ALTER TABLE ... ADD COLUMN on an existing table, nullable. No new partition
-- template: that would be breaking (E.14 #3). The writer puts every health report in the
-- staging table (layout.KEPT_FAMILIES), and retention deletes those behind the native horizon.
ALTER TABLE obs_health_hot ADD COLUMN boot_id BLOB;
ALTER TABLE obs_health_hot ADD COLUMN process_cpu_pct REAL;
ALTER TABLE obs_health_hot ADD COLUMN host_cpu_pct REAL;
ALTER TABLE obs_health_hot ADD COLUMN process_rss_bytes INTEGER;
ALTER TABLE obs_health_hot ADD COLUMN host_memory_used_bytes INTEGER;
ALTER TABLE obs_health_hot ADD COLUMN host_memory_total_bytes INTEGER;
