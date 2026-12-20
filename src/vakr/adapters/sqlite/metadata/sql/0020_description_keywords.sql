-- description: Metadata schema 20: description keywords that admins keep in vakr's database, on the
--   Keywords page, by the API and the command line (META-012, Appendix E.48). A keyword may now give
--   Ignored, and a person may mark an interface "not a WAN circuit". The peer copies both.
-- destructive: false
-- transactional: true
-- recovery: Adds a table and a column and changes the keyword_interest column of the interface table
--   in one transaction; on failure nothing changes and the database stays at schema 19. Fix the
--   cause and rerun `vakr db migrate`, or restore the backup `vakr db migrate` took first.
--   Self-update's rollback restores the metadata.db it backed up before the update (E.14).
-- data-volume: Adds an empty table. Copies each interface's keyword tier aside and back, and
--   rewrites the interface table three times. 100,000 interfaces take under a second.
-- test-impact: MIG-002 (every interface keeps its keyword tier, its tier and its version; a second
--   run changes nothing); META-012 for the store; MPOS-003 for the copy to the peer.

-- match_case holds for word and contains only. A keyword gives a tier, a tag or the WAN page, or
-- more than one; Ignored is a tier a keyword may now give (E.48, replacing E.45 #17).
CREATE TABLE description_keyword (
    id          BLOB    NOT NULL PRIMARY KEY CHECK (length(id) = 16),
    text        TEXT    NOT NULL CHECK (length(text) BETWEEN 1 AND 253),
    match_kind  TEXT    NOT NULL CHECK (match_kind IN ('word', 'contains', 'pattern')),
    match_case  INTEGER NOT NULL CHECK (match_case IN (0, 1)),
    interest    TEXT    CHECK (interest IN ('primary', 'secondary', 'ignored')),
    tag         TEXT    CHECK (length(tag) BETWEEN 1 AND 64),
    wan_circuit INTEGER NOT NULL CHECK (wan_circuit IN (0, 1)),
    sticky      INTEGER NOT NULL CHECK (sticky IN (0, 1)),
    created_at  INTEGER NOT NULL,
    updated_at  INTEGER NOT NULL,
    version     INTEGER NOT NULL CHECK (version >= 1),
    UNIQUE (match_kind, text),
    CHECK (match_case = 0 OR match_kind <> 'pattern'),
    CHECK (interest IS NOT NULL OR tag IS NOT NULL OR wan_circuit = 1)
) STRICT, WITHOUT ROWID;

-- SQLite cannot change a CHECK. The keyword tier's column has no index, trigger or foreign key, so
-- it goes aside, is dropped, and comes back with its rows, as 0017 did for the mark.
CREATE TABLE interface_keyword_0020 (
    id   BLOB NOT NULL PRIMARY KEY,
    tier TEXT
) STRICT, WITHOUT ROWID;
INSERT INTO interface_keyword_0020 (id, tier)
SELECT id, keyword_interest FROM interface WHERE keyword_interest IS NOT NULL;

ALTER TABLE interface DROP COLUMN keyword_interest;
ALTER TABLE interface ADD COLUMN keyword_interest TEXT
    CHECK (keyword_interest IN ('primary', 'secondary', 'ignored'));

-- `version` is not bumped: no interface changed for a collector.
UPDATE interface SET keyword_interest = k.tier
FROM interface_keyword_0020 AS k WHERE k.id = interface.id;
DROP TABLE interface_keyword_0020;

-- A person's mark "not a WAN circuit" takes an interface off the WAN page, whatever a keyword says.
ALTER TABLE interface ADD COLUMN not_wan_circuit INTEGER NOT NULL DEFAULT 0
    CHECK (not_wan_circuit IN (0, 1));
