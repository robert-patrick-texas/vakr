"""Metadata schema 8 (``site.retired``) on SQLite: upgrade with data intact, fresh install (E.37).

Migration 0008 lets an admin remove a site as a soft delete (META-009):
sites are never deleted, so a removed site is marked retired. Every site
stored before the upgrade is in use, so each one reads back unchanged and
not retired, and no version moves, so collectors do not re-plan (MIG-002).
Rows reach the schema-7 file through ``ATTACH`` from a current store, so
they are encoded exactly as the adapter writes them, minus the new column.

Dependencies:
    pytest, sqlite3; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_site_retired_schema.py
"""

import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.sqlite_testkit import migrated_store, raw_rows, raw_write
from vakr.adapters.sqlite.metadata import (
    METADATA_FILE,
    SqliteMetadataStore,
    metadata_family,
    metadata_migrations,
    sqlite_uow_factory,
)
from vakr.adapters.sqlite.migrations import SchemaFamily, SqliteMigrationManager
from vakr.domain.inventory import API_MANAGED


def _schema_7(db: Path) -> None:
    """Create a metadata database at schema 7, the last one without ``site.retired``.

    Args:
        db: The file to create.

    Returns:
        None

    Raises:
        None
    """
    full = metadata_family()
    cut = next(i for i, m in enumerate(full.migrations) if m.name == "site_retired")
    assert cut == 7
    SqliteMigrationManager(db, SchemaFamily(full.name, full.application_id,
                                            full.migrations[:cut])).migrate()  # fmt: skip


def test_mig002_schema_7_upgrades_with_every_site_in_use(tmp_path: Path) -> None:
    """MIG-002, E.37: sites and their devices survive; none is retired; versions unchanged.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    current, db = tmp_path / "current.db", tmp_path / METADATA_FILE
    dal = s.site("Dallas DC1", code="DAL1", region="US-South", tags=frozenset())
    aus = s.site("Austin", code="AUS1", tags=frozenset())
    device = s.device(site_id=dal.id, tags=frozenset(), groups=frozenset())
    store = migrated_store(current)
    with sqlite_uow_factory(store)() as uow:
        uow.sites.add(dal)
        uow.sites.add(aus)
        uow.devices.add(device)
        uow.commit()
    store.close()
    _schema_7(db)
    with closing(sqlite3.connect(db)) as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(site)")]
        assert "retired" not in cols
        conn.execute("ATTACH DATABASE ? AS src", (str(current),))
        names = ", ".join(cols)
        conn.execute(f"INSERT INTO main.site ({names}) SELECT {names} FROM src.site")  # noqa: S608
        conn.execute("INSERT INTO main.device SELECT * FROM src.device")
        conn.commit()
    applied = metadata_migrations(db).migrate()
    assert [(m.version, m.name) for m in applied] == [(8, "site_retired")]
    upgraded = SqliteMetadataStore(db)
    with sqlite_uow_factory(upgraded)() as uow:
        assert (uow.sites.get(dal.id), uow.sites.get(aus.id)) == (dal, aus)
        assert uow.devices.get(device.id) == device
    upgraded.close()
    assert raw_rows(db, "SELECT name, version, retired FROM site ORDER BY name") == [
        ("Austin", 1, 0), ("Dallas DC1", 1, 0)]  # fmt: skip


def test_mig001_a_fresh_database_stores_a_retired_site(tmp_path: Path) -> None:
    """MIG-001, META-009: the column is a required 0 or 1; a retired site reads back retired.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    store = migrated_store(db)
    gone = s.site("Closed DC9", code="CLS9", tags=frozenset(), managed_by=API_MANAGED)
    with sqlite_uow_factory(store)() as uow:
        uow.sites.add(gone)
        uow.commit()
    with sqlite_uow_factory(store)() as uow:
        stored = uow.sites.update(replace(gone, retired=True), writer=API_MANAGED)
        uow.commit()
    assert (stored.retired, stored.version) == (True, 2)
    with sqlite_uow_factory(store)() as uow:
        assert uow.sites.get(gone.id) == stored
    store.close()
    status = metadata_migrations(db).require_current()
    assert status.version == len(metadata_family().migrations) == 8
    columns = {r[1]: (r[2], r[3], r[4]) for r in raw_rows(db, "PRAGMA table_info(site)")}
    assert columns["retired"] == ("INTEGER", 1, "0")
    with pytest.raises(sqlite3.IntegrityError):
        raw_write(db, "UPDATE site SET retired = 2")
    with pytest.raises(sqlite3.IntegrityError):  # still never deleted (META-009)
        raw_write(db, "DELETE FROM site")
    migration = metadata_family().migrations[7]
    assert (migration.destructive, migration.transactional) == (False, True)
    assert "META-009" in migration.description
    assert "MIG-002" in migration.test_impact
