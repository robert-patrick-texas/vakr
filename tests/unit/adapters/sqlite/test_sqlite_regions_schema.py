"""Metadata schema 10 (regions and site codes) on SQLite: CFG-015, MIG-002, E.41 #10 and #11.

Migration 0010 makes a region of each region text, rebuilds the site table so
that a name is unique in its region only, and clears the codes that sites
share. Each test starts from a schema 9 database written row by row, because
no current code can write one.

Dependencies:
    pytest, sqlite3; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_regions_schema.py
"""

import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.sqlite_old_schema import copy_rows, database_before
from tests.unit.adapters.sqlite.sqlite_testkit import migrated_store, raw_rows, raw_write
from vakr.adapters.sqlite.metadata import (
    METADATA_FILE,
    SqliteMetadataStore,
    metadata_family,
    metadata_migrations,
    sqlite_uow_factory,
)
from vakr.adapters.sqlite.metadata.replica_set import TABLES
from vakr.domain.ids import DeviceId, InterfaceId, RegionId, SiteId, TagId
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.inventory import API_MANAGED, ManagedBy, Site
from vakr.domain.ownership import ManagedByKind
from vakr.domain.paging import PageRequest
from vakr.domain.regions import Region

IMPORTED = ManagedBy(ManagedByKind.API, "import")
FILED = ManagedBy.file("inventory.toml")
TAG = UUID(int=0x018F_0000_0000_7000_8000_0000_0000_0F01)
DEVICE = UUID(int=0x018F_0000_0000_7000_8000_0000_0000_0D01)
PORT = UUID(int=0x018F_0000_0000_7000_8000_0000_0000_0E01)


def site_id(number: int) -> UUID:
    """Return a fixed site ID with zero bytes in it, so that order and encoding are tested.

    Args:
        number: The order of the site.

    Returns:
        UUID: The ID.

    Raises:
        None
    """
    return UUID(int=0x018F_0000_0000_7000_8000_0000_0000_0000 + number)


SITES = (
    (3, "dal2", "DAL2", "us-south ", API_MANAGED, 4, 0),
    (1, "dal1", "DAL1", "US-South", IMPORTED, 2, 0),
    (2, "dal3", "dal1", "US-SOUTH", FILED, 1, 1),
    (4, "fra", "FRA", "EMEA", IMPORTED, 1, 0),
    (5, "lab", "LAB", None, API_MANAGED, 1, 0),
    (6, "evry", "EVRY", "Évry", API_MANAGED, 1, 0),
    (7, "evry2", "EVRY2", "évry", API_MANAGED, 1, 0),
    (8, "blank", "BLANK", " ", API_MANAGED, 1, 0),
    (9, "dfw", "DFW1", None, FILED, 1, 0),
    (10, "annex", "Dfw", None, FILED, 1, 0),  # the name of another site
)
"""Number, name, code, region text, owner, version, retired."""


def schema_9(db: Path) -> None:
    """Create a schema 9 database with ``SITES``, and a tag, a device and a port at site 1.

    Args:
        db: The file to create.

    Returns:
        None

    Raises:
        None
    """
    assert database_before(db, "regions") == 9
    with closing(sqlite3.connect(db)) as conn:
        conn.executemany(
            "INSERT INTO site (id, name, code, region, time_zone, description, managed_by_kind, "
            "managed_by_source, version, retired) VALUES (?, ?, ?, ?, 'America/Chicago', 'x', "
            "?, ?, ?, ?)",
            [(site_id(n).bytes, name, code, region, by.kind.value, by.source, version, retired)
             for n, name, code, region, by, version, retired in SITES],
        )  # fmt: skip
        conn.commit()
    current = db.with_suffix(".current")
    tag = s.tag(id=TagId(TAG))
    site = s.site("dal1", id=SiteId(site_id(1)), tags=frozenset({tag.id}))
    device = s.device(id=DeviceId(DEVICE), site_id=site.id)
    annotation = InterfaceAnnotation(site_override=site.id)
    store = migrated_store(current)
    with sqlite_uow_factory(store)() as uow:
        uow.tags.add(tag)
        uow.sites.add(site)
        uow.devices.add(device)
        uow.interfaces.add(s.interface(device.id, id=InterfaceId(PORT), annotation=annotation))
        uow.commit()
    store.close()
    copy_rows(current, db, "tag", "site_tag", "device", "interface")


def migrate(db: Path) -> tuple[list[Region], dict[str, Site]]:
    """Run the migration and read every region and site through the adapter.

    Args:
        db: A schema 9 database.

    Returns:
        tuple[list[Region], dict[str, Site]]: Regions by name, and sites by their name.

    Raises:
        None
    """
    applied = metadata_migrations(db).migrate()
    assert (applied[0].version, applied[0].name) == (10, "regions")
    store = SqliteMetadataStore(db)
    with sqlite_uow_factory(store)() as uow:
        regions = list(uow.regions.list_page(PageRequest()).items)
        sites = {x.name: x for x in uow.sites.list_page(PageRequest()).items}
        device, port = uow.devices.get(DeviceId(DEVICE)), uow.interfaces.get(InterfaceId(PORT))
    store.close()
    assert device is not None
    assert port is not None
    assert device.site_id == port.annotation.site_override == site_id(1)
    assert raw_rows(db, "PRAGMA foreign_key_check") == []
    return regions, sites


def test_cfg015_region_texts_become_records_and_sites_stay(tmp_path: Path) -> None:
    """CFG-015, E.41 #10: one region for each text, A to Z without case; nothing else moves.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    schema_9(db)
    regions, sites = migrate(db)
    assert [(r.name, r.managed_by) for r in regions] == [
        ("EMEA", IMPORTED),
        ("US-South", FILED),  # the lowest site's spelling; the file owns site 2 of the group
        ("\u00c9vry", API_MANAGED),
        ("\u00e9vry", API_MANAGED),  # only A to Z are folded
    ]
    assert {(r.code, r.parent_id, r.description, r.version, r.retired) for r in regions} == {
        (None, None, "", 1, False)
    }
    of = {r.name: r.id for r in regions}
    assert {name: x.region_id for name, x in sites.items()} == {
        "dal1": of["US-South"], "dal2": of["US-South"], "dal3": of["US-South"],
        "fra": of["EMEA"], "lab": None, "blank": None,
        "evry": of["\u00c9vry"], "evry2": of["\u00e9vry"],
        "dfw": None, "annex": None,
    }  # fmt: skip
    for number, name, _, _, owner, version, retired in SITES:
        site = sites[name]
        assert (site.id, site.managed_by) == (site_id(number), owner)
        assert (site.version, site.retired) == (version, bool(retired))
        assert (site.time_zone, site.description) == ("America/Chicago", "x")
    assert sites["dal1"].tags == {TAG}


def test_cfg015_a_code_that_sites_share_is_cleared_on_all(tmp_path: Path) -> None:
    """CFG-015, E.41 #11: a code that is another site's code or name goes; its own name stays.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    schema_9(db)
    _, sites = migrate(db)
    assert {name: x.code for name, x in sites.items()} == {
        "dal1": None, "dal3": None, "dal2": "DAL2", "fra": "FRA", "lab": "LAB",
        "evry": "EVRY", "evry2": "EVRY2", "blank": "BLANK", "dfw": "DFW1", "annex": None,
    }  # fmt: skip


def test_mig005_every_old_code_and_region_text_is_kept(tmp_path: Path) -> None:
    """MIG-005: the migration removes no stored text, so it needs no confirmation.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    schema_9(db)
    migrate(db)
    kept = raw_rows(db, "SELECT site_id, code, region FROM site_before_0010 ORDER BY site_id")
    assert kept == [
        (site_id(n).bytes, code, region) for n, _, code, region, *_ in sorted(SITES)
    ]  # ``dal1`` beside ``DAL1``, and ``us-south `` with its space
    assert "site_before_0010" not in {table for table, _ in TABLES}  # the peer makes its own


def test_cfg015_both_nodes_make_the_same_regions(tmp_path: Path) -> None:
    """CFG-015, MPOS-003: two nodes that migrate on their own hold equal metadata after it.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    digests = []
    for node in ("primary", "peer"):
        db = tmp_path / node / METADATA_FILE
        db.parent.mkdir()
        schema_9(db)
        regions, _ = migrate(db)
        assert all(r.id.version == 7 for r in regions)
        assert not {r.id for r in regions} & {RegionId(site_id(n)) for n, *_ in SITES}
        store = SqliteMetadataStore(db)
        with sqlite_uow_factory(store)() as uow:
            digests.append([(r.id, r.name) for r in uow.regions.list_page(PageRequest()).items])
        store.close()
    assert digests[0] == digests[1]


def test_mig001_the_guards_of_the_rebuilt_tables_hold(tmp_path: Path) -> None:
    """MIG-001, META-009, META-014, META-015: the schema itself keeps names, codes and rows.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    schema_9(db)
    migrate(db)
    for sql in (
        "DELETE FROM site",
        "DELETE FROM region",
        "UPDATE site SET retired = 2",
        "UPDATE region SET retired = 2",
        "UPDATE site SET code = 'lab' WHERE name = 'fra'",
        "UPDATE site SET name = 'dal1' WHERE name = 'dal2'",
        "UPDATE region SET name = 'us-SOUTH' WHERE name = 'EMEA'",
    ):
        with pytest.raises(sqlite3.IntegrityError):
            raw_write(db, sql)
    raw_write(db, "UPDATE site SET name = 'dal1' WHERE name = 'fra'")  # in another region
    columns = {r[1] for r in raw_rows(db, "PRAGMA table_info(site)")}
    assert "region_id" in columns
    assert "region" not in columns
    migration = metadata_family().migrations[9]
    assert (migration.destructive, migration.transactional) == (False, True)
    assert "META-015" in migration.description
    assert "CFG-015" in migration.test_impact


def test_mig002_a_new_database_starts_with_no_region(tmp_path: Path) -> None:
    """MIG-002: the migration also runs on a database with no site.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    store = migrated_store(tmp_path / METADATA_FILE)
    with sqlite_uow_factory(store)() as uow:
        assert uow.regions.list_page(PageRequest()).total == 0
    store.close()


def test_cfg015_the_rebuild_does_not_read_every_interface_for_each_site(tmp_path: Path) -> None:
    """CFG-015, E.26: SQLite's work grows with sites plus interfaces, not with their product.

    Dropping the site table looks up every site among the interfaces' site
    overrides. The work is counted in SQLite's own steps, so a slow host does
    not change the result.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db, sites, ports = tmp_path / METADATA_FILE, 300, 3_000
    schema_9(db)
    ids = [(UUID(int=site_id(0).int + (n << 16)).bytes,) for n in range(1, max(sites, ports) + 1)]
    with closing(sqlite3.connect(db)) as conn:
        conn.executemany("INSERT INTO site SELECT ?1, hex(?1), hex(?1), region, time_zone, "
                         "description, managed_by_kind, managed_by_source, version, retired "
                         "FROM site WHERE name = 'lab'", ids[:sites])  # fmt: skip
        columns = [r[1] for r in conn.execute("PRAGMA table_info(interface)")]
        keep = ", ".join(c for c in columns if c not in ("id", "if_name"))
        conn.executemany(f"INSERT INTO interface (id, if_name, {keep}) "  # noqa: S608
                         f"SELECT ?1, hex(?1), {keep} FROM interface WHERE if_name = 'Gi1/0/1'",
                         ids[:ports])  # fmt: skip
        conn.commit()
        steps: list[int] = []
        conn.execute("PRAGMA foreign_keys = ON")
        conn.set_progress_handler(lambda: steps.append(1), 1_000)
        conn.executescript("BEGIN;\n" + metadata_family().migrations[9].sql + "\nCOMMIT;")
        left = conn.execute("SELECT name FROM sqlite_schema WHERE sql LIKE '%site_override%' "
                            "AND type = 'index'").fetchall()  # fmt: skip
    assert len(steps) * 1_000 < sites * ports  # without the index: several steps for each pair
    assert left == []  # the index served the migration only
