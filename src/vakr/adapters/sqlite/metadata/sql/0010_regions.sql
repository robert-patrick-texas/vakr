-- description: Metadata schema 10: regions as records, which may be inside one another, and
--   site codes that are optional and unique (META-006, META-014, META-015, ADR-037, Appendix
--   E.41). A code that is also another site's code or name, without regard to case, is
--   cleared. Every old code and region text stays in site_before_0010.
-- destructive: false
-- transactional: true
-- recovery: Makes the region table and rebuilds the site table in one transaction; on failure
--   nothing changes and the database stays at schema 9. Fix the cause and rerun `vakr db
--   migrate`, or restore the backup `vakr db migrate` took first. Self-update's rollback
--   restores the metadata.db it backed up before the update, at schema 9 (E.14).
-- data-volume: Copies the site table twice, at most 10,000 rows (E.26), and reads the
--   interfaces once for an index that only this migration uses. Takes about half a second
--   with 100,000 interfaces.
-- test-impact: MIG-002 and CFG-015 (schema 9 upgrades with every site, device and tag in
--   place, and with the same regions on both nodes); the metadata contract suites run on
--   this schema.

-- Rows of other tables point at sites while the table is rebuilt; they are checked at COMMIT.
PRAGMA defer_foreign_keys = ON;

-- A region is never deleted (META-009); `retired` is the soft delete. A name is unique in its
-- parent without regard to the case of A to Z, retired regions included. NULLs are distinct in
-- an index, so a region with no parent counts under x''.
CREATE TABLE region (
    id                BLOB    NOT NULL PRIMARY KEY CHECK (length(id) = 16),
    name              TEXT    NOT NULL,
    code              TEXT,
    parent_id         BLOB    REFERENCES region (id),
    description       TEXT    NOT NULL,
    managed_by_kind   TEXT    NOT NULL,
    managed_by_source TEXT    NOT NULL,
    version           INTEGER NOT NULL CHECK (version >= 1),
    retired           INTEGER NOT NULL DEFAULT 0 CHECK (retired IN (0, 1))
) STRICT, WITHOUT ROWID;
CREATE UNIQUE INDEX region_by_parent_name
    ON region (coalesce(parent_id, x''), name COLLATE NOCASE);
CREATE TRIGGER region_never_deleted BEFORE DELETE ON region
BEGIN SELECT RAISE(ABORT, 'metadata records are retired, never deleted'); END;

-- Each region text becomes a region with no parent; texts that differ only in case or outer
-- spaces become one. The peer runs this on its own copy, so both nodes must make the same
-- record: the name and the ID come from the group's lowest site ID. The ID is that site's with
-- its last seven bytes turned by one, which keeps the UUID version and maps no two sites to one
-- region. The inventory file owns the region if it owns a site of the group, because the
-- migrated file declares the region; otherwise the lowest site's owner does.
INSERT INTO region (id, name, description, managed_by_kind, managed_by_source, version)
SELECT CAST(substr(id, 1, 9) || substr(id, 11, 6) || substr(id, 10, 1) AS BLOB), label, '',
       owner_kind, owner_source, 1
FROM (
    SELECT id, trim(region) AS label,
           row_number() OVER (PARTITION BY trim(region) COLLATE NOCASE ORDER BY id) AS place,
           first_value(managed_by_kind) OVER owners AS owner_kind,
           first_value(managed_by_source) OVER owners AS owner_source
    FROM site
    WHERE trim(coalesce(region, '')) <> ''
    WINDOW owners AS (
        PARTITION BY trim(region) COLLATE NOCASE ORDER BY managed_by_kind = 'file' DESC, id)
)
WHERE place = 1;

-- Nothing is lost (MIG-005): each site's code and region text stay here as they were, with the
-- codes cleared below and the spellings folded above. Nothing reads this table, the peer
-- doesn't copy it, and a later release may drop it.
CREATE TABLE site_before_0010 (
    site_id BLOB NOT NULL PRIMARY KEY CHECK (length(site_id) = 16),
    code    TEXT NOT NULL,
    region  TEXT
) STRICT, WITHOUT ROWID;
INSERT INTO site_before_0010 (site_id, code, region) SELECT id, code, region FROM site;

-- SQLite cannot drop the UNIQUE of a column, and a renamed copy fails the foreign key check at
-- COMMIT. So the rows go aside, the table is dropped and made again, and the rows come back.
CREATE TABLE site_aside AS SELECT * FROM site;
CREATE INDEX site_aside_by_name ON site_aside (name COLLATE NOCASE);  -- goes with the table
-- The drop looks for each site among the site overrides; without an index it would read every
-- interface for every site.
CREATE INDEX interface_by_override ON interface (site_override)
    WHERE site_override IS NOT NULL;
DROP TABLE site;
CREATE TABLE site (
    id                BLOB    NOT NULL PRIMARY KEY CHECK (length(id) = 16),
    name              TEXT    NOT NULL,
    code              TEXT,
    region_id         BLOB    REFERENCES region (id),
    time_zone         TEXT,
    description       TEXT    NOT NULL,
    managed_by_kind   TEXT    NOT NULL,
    managed_by_source TEXT    NOT NULL,
    version           INTEGER NOT NULL CHECK (version >= 1),
    retired           INTEGER NOT NULL DEFAULT 0 CHECK (retired IN (0, 1))
) STRICT, WITHOUT ROWID;

-- A device named a site by its name alone until now. So a code that is another site's name
-- goes too: the same text must still mean the same site (E.41 decision 11).
-- `version` is not bumped: no site changed for a collector. The new regions raise the change
-- counter once, so each collector re-plans once after the upgrade, which restarts it anyway.
INSERT INTO site (id, name, code, region_id, time_zone, description, managed_by_kind,
                  managed_by_source, version, retired)
SELECT s.id, s.name,
       CASE WHEN count(*) OVER (PARTITION BY s.code COLLATE NOCASE) = 1
             AND NOT EXISTS (SELECT 1 FROM site_aside AS o
                             WHERE o.name = s.code COLLATE NOCASE AND o.id <> s.id)
            THEN s.code END,
       r.id, s.time_zone, s.description, s.managed_by_kind, s.managed_by_source, s.version,
       s.retired
FROM site_aside AS s
LEFT JOIN region AS r
    ON coalesce(r.parent_id, x'') = x'' AND r.name = trim(s.region) COLLATE NOCASE;
DROP TABLE site_aside;
DROP INDEX interface_by_override;

-- A site's name is unique in its region and compares exactly. A code is unique among all sites
-- without regard to case. Retired sites keep both.
CREATE UNIQUE INDEX site_by_region_name ON site (coalesce(region_id, x''), name);
CREATE UNIQUE INDEX site_by_code ON site (code COLLATE NOCASE) WHERE code IS NOT NULL;
CREATE TRIGGER site_never_deleted BEFORE DELETE ON site
BEGIN SELECT RAISE(ABORT, 'metadata records are retired, never deleted'); END;
