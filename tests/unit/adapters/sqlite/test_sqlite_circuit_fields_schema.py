"""Metadata schema 11 (the circuit fields of ADR-037) on SQLite (META-007, MIG-002, E.41 #17).

Migration 0011 adds the circuit fields to an interface and makes both
rates from the contracted rate. The old column stays with its exact value,
so the migration removes nothing, and nothing in vakr reads it. The tests
name the migration, not its neighbours, so they hold whatever runs between
0009 and 0011.

Dependencies:
    pytest, sqlite3; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_circuit_fields_schema.py
"""

from pathlib import Path

from tests.contract import contract_samples as s
from tests.contract.contracted_rates import ABOVE_THE_BOUND, ROUNDED
from tests.unit.adapters.sqlite.sqlite_old_schema import copy_rows, database_before
from tests.unit.adapters.sqlite.sqlite_testkit import migrated_store, raw_rows, raw_write
from vakr.adapters.sqlite.metadata import (
    METADATA_FILE,
    SqliteMetadataStore,
    metadata_family,
    metadata_migrations,
    sqlite_uow_factory,
)
from vakr.adapters.sqlite.metadata.specs_interface import INTERFACE
from vakr.domain.interfaces import InterfaceAnnotation


def test_mig002_a_contracted_rate_becomes_both_rates(tmp_path: Path) -> None:
    """MIG-002, E.41 #17: rounded half up, bounded, the exact old value kept; no version moves.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    current, db = tmp_path / "current.db", tmp_path / METADATA_FILE
    expected = ROUNDED | dict.fromkeys(ABOVE_THE_BOUND, 10**13)
    device = s.device(tags=frozenset(), groups=frozenset())
    plain = s.interface(device.id, "Lo0")
    wan = [s.interface(device.id, f"Gi0/{n}") for n in range(len(expected))]
    store = migrated_store(current)
    with sqlite_uow_factory(store)() as uow:
        uow.devices.add(device)
        for iface in (plain, *wan):
            uow.interfaces.add(iface)
        uow.commit()
    store.close()
    database_before(db, "circuit_fields")
    copy_rows(current, db, "device", "interface")
    for iface, contracted in zip(wan, expected, strict=True):
        raw_write(db, "UPDATE interface SET contracted_bps = ? WHERE id = ?",
                  (contracted, iface.id.bytes))  # fmt: skip

    applied = metadata_migrations(db).migrate()

    assert next(m.name for m in applied) == "circuit_fields"  # later schemas follow it
    upgraded = SqliteMetadataStore(db)
    with sqlite_uow_factory(upgraded)() as uow:
        assert uow.interfaces.get(plain.id) == plain
        for iface, rate in zip(wan, expected.values(), strict=True):
            found = uow.interfaces.get(iface.id)
            assert found is not None
            assert found.annotation == InterfaceAnnotation(down_bps=rate, up_bps=rate)
            assert found.version == 1  # nothing re-planned
    upgraded.close()
    kept = raw_rows(db, "SELECT contracted_bps FROM interface WHERE contracted_bps IS NOT NULL")
    assert sorted(value for (value,) in kept) == sorted(expected)


def test_mig005_the_migration_removes_nothing_and_the_old_column_is_dead(tmp_path: Path) -> None:
    """MIG-005, E.41: not destructive, because the old column stays; no mapping names it.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    migrated_store(db).close()
    columns = {r[1] for r in raw_rows(db, "PRAGMA table_info(interface)")}
    assert columns - set(INTERFACE.columns) == {"contracted_bps"}
    migration = next(m for m in metadata_family().migrations if m.name == "circuit_fields")
    assert (migration.destructive, migration.transactional) == (False, True)
    assert "DROP" not in migration.sql
    assert "META-007" in migration.description
