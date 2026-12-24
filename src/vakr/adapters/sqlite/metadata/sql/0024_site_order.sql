-- description: Metadata schema 24: our order of the devices at a site, with a mark for key devices,
--   and the display settings of the latency views (LIFE-007, Appendix E.60). The peer copies both.
-- destructive: false
-- transactional: true
-- recovery: Adds two empty tables and an index in one transaction; on failure nothing changes and
--   the database stays at schema 23. Fix the cause and rerun `vakr db migrate`, or restore the
--   backup `vakr db migrate` took first. Self-update's rollback restores the metadata.db it backed
--   up before the update (E.14).
-- data-volume: Adds two empty tables. No row is rewritten.
-- test-impact: MIG-002 (a database of the release before keeps every row and version; a second run
--   changes nothing); the contract suite of the order and of the settings; MPOS-003 for the peer.

-- The order stands beside the device, not in its record: a person's order changes nothing that is
-- collected, so it moves no version and no updated_at, and a pull from hirdir can't overwrite it
-- (E.60 #20). A row holds at the site that it names: a device that moved has no place (E.60 #22).
CREATE TABLE site_device_order (
    device_id  BLOB    NOT NULL PRIMARY KEY REFERENCES device (id) ON DELETE CASCADE,
    site_id    BLOB    NOT NULL REFERENCES site (id) ON DELETE CASCADE,
    place      INTEGER CHECK (place BETWEEN 0 AND 1000000),
    key_device INTEGER NOT NULL CHECK (key_device IN (0, 1)),
    CHECK (place IS NOT NULL OR key_device = 1)
) STRICT, WITHOUT ROWID;
CREATE INDEX site_device_order_site ON site_device_order (site_id);

-- One row for the installation. No row: nobody changed the values that vakr came with.
CREATE TABLE display_setting (
    id         INTEGER NOT NULL PRIMARY KEY CHECK (id = 1),
    moves      TEXT    NOT NULL CHECK (moves IN ('large', '10ms', '5ms')),
    shadows    TEXT    NOT NULL CHECK (shadows IN ('5', '12', 'all')),
    updated_at INTEGER NOT NULL,
    version    INTEGER NOT NULL CHECK (version >= 2)
) STRICT, WITHOUT ROWID;
