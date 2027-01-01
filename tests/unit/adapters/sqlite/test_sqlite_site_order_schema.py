"""Metadata schema 24: a site's order of devices, and the display settings (MIG-002, E.60).

A database of the release before gets two empty tables. Every device and site
keeps its row and its version, so no collector plans anything again. A place goes
with its device or its site.

Dependencies:
    pytest, sqlite3; the SQLite metadata adapter.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_site_order_schema.py
"""

import sqlite3
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.sqlite_old_schema import filled_before, migrate_through
from tests.unit.adapters.sqlite.sqlite_testkit import raw_rows, raw_write
from vakr.adapters.sqlite.metadata import (
    METADATA_FILE,
    SqliteMetadataStore,
    metadata_migrations,
    sqlite_uow_factory,
)
from vakr.domain.display import DisplaySettings
from vakr.domain.site_order import DevicePlace


def test_mig002_the_tables_start_empty_and_no_version_moves(tmp_path: Path) -> None:
    """MIG-002, E.60 #20: devices and sites keep their rows; a second run does nothing.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    site = s.site(tags=frozenset())
    device = s.device(site_id=site.id, tags=frozenset(), groups=frozenset())

    def fill(uow) -> None:
        """Add a site with a device.

        Args:
            uow: The unit of work.

        Returns:
            None

        Raises:
            None
        """
        uow.sites.add(site)
        uow.devices.add(device)

    filled_before(db, "site_order", fill, "site", "device")
    assert migrate_through(db, "site_order") == ("site_order",)
    assert migrate_through(db, "site_order") == ()
    metadata_migrations(db).migrate()  # the store below reads today's schema
    store = SqliteMetadataStore(db)
    with sqlite_uow_factory(store)() as uow:
        assert (uow.sites.get(site.id), uow.devices.get(device.id)) == (site, device)
        assert (uow.places.list_all(limit=10), uow.display.get()) == ((), DisplaySettings())
        uow.places.put([DevicePlace(device.id, site.id, 5, True)])
        uow.commit()
    store.close()
    refused = (
        "UPDATE site_device_order SET place = 1000001",
        "UPDATE site_device_order SET place = NULL, key_device = 0",  # it would say nothing
        "INSERT INTO display_setting VALUES (2, 'large', '12', 0, 2)",
        "INSERT INTO display_setting VALUES (1, '7ms', '12', 0, 2)",
    )
    for sql in refused:
        with pytest.raises(sqlite3.IntegrityError):
            raw_write(db, sql, ())
    raw_write(db, "PRAGMA foreign_keys = ON", ())
    assert raw_rows(db, "SELECT place, key_device FROM site_device_order") == [(5, 1)]
    foreign = raw_rows(db, "PRAGMA foreign_key_list(site_device_order)")
    assert {(f[2], f[6]) for f in foreign} == {("device", "CASCADE"), ("site", "CASCADE")}
