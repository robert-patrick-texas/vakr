"""Metadata schema 14 (a blank rate takes the port speed) on SQLite (META-007, MIG-002, E.41 #18).

Until schema 13 one rate alone counted in both directions. Migration 0014
copies it to the blank direction, so that utilization stays as it was.

Dependencies:
    pytest; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_circuit_rates_schema.py
"""

from pathlib import Path

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.sqlite_old_schema import copy_rows, database_before
from tests.unit.adapters.sqlite.sqlite_testkit import migrated_store, raw_rows, raw_write
from vakr.adapters.sqlite.metadata import METADATA_FILE, metadata_migrations, sqlite_uow_factory
from vakr.domain.interfaces import InterfaceAnnotation

M = 1_000_000
STORED = {  # interface name: (port_bps, down_bps, up_bps) before the migration
    "Gi0/0": (None, 100 * M, None),
    "Gi0/1": (1000 * M, None, 40 * M),
    "Gi0/2": (None, 200 * M, 20 * M),
    "Gi0/3": (1000 * M, None, None),
    "Gi0/4": (None, None, None),
}


def test_mig002_one_rate_fills_the_blank_direction_and_the_rest_stays(tmp_path: Path) -> None:
    """MIG-002, E.41 #12 and #18: one rate is copied; two rates, or none, stay; no version moves.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    current, db = tmp_path / "current.db", tmp_path / METADATA_FILE
    device = s.device(tags=frozenset(), groups=frozenset())
    store = migrated_store(current)
    with sqlite_uow_factory(store)() as uow:
        uow.devices.add(device)
        for name in STORED:
            uow.interfaces.add(s.interface(device.id, name, annotation=InterfaceAnnotation()))
        uow.commit()
    store.close()
    database_before(db, "circuit_rates")
    copy_rows(current, db, "device", "interface")
    for name, rates in STORED.items():
        raw_write(db, "UPDATE interface SET port_bps = ?, down_bps = ?, up_bps = ? "
                  "WHERE if_name = ?", (*rates, name))  # fmt: skip

    applied = metadata_migrations(db).migrate()

    assert next(m.name for m in applied) == "circuit_rates"  # later schemas follow it
    read = "SELECT if_name, port_bps, down_bps, up_bps, version FROM interface ORDER BY if_name"
    assert raw_rows(db, read) == [
        ("Gi0/0", None, 100 * M, 100 * M, 1),
        ("Gi0/1", 1000 * M, 40 * M, 40 * M, 1),
        ("Gi0/2", None, 200 * M, 20 * M, 1),
        ("Gi0/3", 1000 * M, None, None, 1),
        ("Gi0/4", None, None, None, 1),
    ]
