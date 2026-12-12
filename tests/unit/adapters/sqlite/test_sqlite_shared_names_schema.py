"""Metadata schema 9 (the shared names of ADR-037) on SQLite: three columns renamed (E.41).

Migration 0009 renames a site's ``timezone`` to ``time_zone``, and an
interface's ``provider`` and ``circuit_id`` to ``carrier`` and
``carrier_circuit_id`` (META-006, META-007). Every value stays, and no
version moves, so collectors do not re-plan (MIG-002).

Dependencies:
    pytest, sqlite3; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_shared_names_schema.py
"""

import sqlite3
from dataclasses import replace
from pathlib import Path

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
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.inventory import API_MANAGED


def test_mig002_schema_8_upgrades_with_the_renamed_values(tmp_path: Path) -> None:
    """MIG-002, META-006, META-007: each value reads back under its new name; no version moves.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    current, db = tmp_path / "current.db", tmp_path / METADATA_FILE
    dal = s.site("Dallas DC1", code="DAL1", time_zone="America/Chicago")
    aus = s.site("Austin", code="AUS1")
    device = s.device(site_id=dal.id, tags=frozenset(), groups=frozenset())
    circuit = InterfaceAnnotation(is_wan_circuit=True, carrier="Example ISP",
                                  carrier_circuit_id="CKT-0001", contracted_bps=10**8)  # fmt: skip
    wan = s.interface(device.id, "Gi1", annotation=circuit)
    lan = s.interface(device.id, "Gi2")
    store = migrated_store(current)
    with sqlite_uow_factory(store)() as uow:
        uow.sites.add(dal)
        uow.sites.add(aus)
        closed = uow.sites.update(replace(aus, retired=True), writer=API_MANAGED)
        uow.devices.add(device)
        uow.interfaces.add(wan)
        uow.interfaces.add(lan)
        uow.commit()
    store.close()
    assert database_before(db, "shared_names") == 8
    copy_rows(current, db, "site", "device", "interface")
    assert raw_rows(db, "SELECT timezone FROM site ORDER BY name") == [
        (None,),
        ("America/Chicago",),
    ]
    stored = "SELECT provider, circuit_id FROM interface ORDER BY if_name"
    assert raw_rows(db, stored) == [("Example ISP", "CKT-0001"), (None, None)]

    applied = metadata_migrations(db).migrate()

    assert (applied[0].version, applied[0].name) == (9, "shared_names")
    upgraded = SqliteMetadataStore(db)
    with sqlite_uow_factory(upgraded)() as uow:
        assert (uow.sites.get(dal.id), uow.sites.get(aus.id)) == (dal, closed)
        assert (uow.interfaces.get(wan.id), uow.interfaces.get(lan.id)) == (wan, lan)
    upgraded.close()
    assert raw_rows(db, "SELECT name, version FROM site ORDER BY name") == [
        ("Austin", 2), ("Dallas DC1", 1)]  # fmt: skip
    assert raw_rows(db, "SELECT DISTINCT version FROM interface") == [(1,)]  # nothing re-planned


def test_mig001_the_old_column_names_are_gone(tmp_path: Path) -> None:
    """MIG-001, E.41 decision 1: one name for each fact; the guards of 0001 still hold.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    store = migrated_store(db)
    with sqlite_uow_factory(store)() as uow:
        uow.sites.add(s.site())
        uow.commit()
    store.close()
    site = {r[1] for r in raw_rows(db, "PRAGMA table_info(site)")}
    iface = {r[1] for r in raw_rows(db, "PRAGMA table_info(interface)")}
    assert "time_zone" in site
    assert "timezone" not in site
    assert {"carrier", "carrier_circuit_id"} <= iface
    assert not {"provider", "circuit_id"} & iface
    with pytest.raises(sqlite3.IntegrityError):  # never deleted (META-009)
        raw_write(db, "DELETE FROM site")
    migration = metadata_family().migrations[8]
    assert (migration.destructive, migration.transactional) == (False, True)
    assert "META-007" in migration.description
    assert "MIG-002" in migration.test_impact
