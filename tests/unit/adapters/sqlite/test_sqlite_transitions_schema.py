"""Lifecycle transitions go with their interface and device (LIFE-006, E.51, metadata schema 22).

vakr never deletes an interface or a device (META-009), but a demoted primary's
replica pull removes the rows that the new primary lacks, with the
never-deleted guards dropped. The foreign keys of ``interface_transition``
cascade, so no transition holds such a pull back.

Dependencies:
    pytest; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_transitions_schema.py
"""

import sqlite3
from contextlib import closing
from pathlib import Path

from tests.contract import contract_samples as s
from vakr.adapters.sqlite.metadata import (
    METADATA_FILE,
    SqliteMetadataStore,
    metadata_migrations,
    sqlite_uow_factory,
)
from vakr.domain.enums import InterfaceLifecycle
from vakr.domain.lifecycle import LifecycleReason, LifecycleSource, LifecycleTransition

COUNT = "SELECT count(*) FROM interface_transition"
ACTIVE, INACTIVE = InterfaceLifecycle.ACTIVE, InterfaceLifecycle.INACTIVE


def test_life006_transitions_go_with_their_interface_and_device(tmp_path: Path) -> None:
    """LIFE-006, E.51: deleting an interface, or its device, deletes its transitions.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    metadata_migrations(db).migrate()
    dev, other = s.device("core1"), s.device("core2")
    ifaces = [s.interface(dev.id, "Gi1/0/1"), s.interface(dev.id, "Gi1/0/2"),
              s.interface(other.id, "Gi1/0/1")]  # fmt: skip
    down = LifecycleTransition(ACTIVE, INACTIVE, LifecycleReason.OPER_NOT_UP, s.T0,
                               LifecycleSource.STAGE1)  # fmt: skip
    store = SqliteMetadataStore(db)
    with sqlite_uow_factory(store)() as uow:
        uow.devices.add(dev)
        uow.devices.add(other)
        for iface in ifaces:
            uow.interfaces.add(iface)
            uow.interfaces.set_lifecycle(iface.id, INACTIVE, expected_version=1, at=s.T0,
                                         inactive_since=s.T0, transitions=(down,))  # fmt: skip
        uow.commit()
    store.close()
    with closing(sqlite3.connect(db, autocommit=True)) as conn:
        conn.execute("PRAGMA foreign_keys = ON")  # as every vakr connection sets it
        for guard in ("interface_never_deleted", "device_never_deleted"):
            conn.execute(f"DROP TRIGGER {guard}")  # as the replica's pull does
        conn.execute("DELETE FROM interface WHERE id = ?", (ifaces[0].id.bytes,))
        assert conn.execute(COUNT).fetchone() == (2,)
        conn.execute("DELETE FROM interface WHERE device_id = ?", (other.id.bytes,))
        conn.execute("DELETE FROM device WHERE id = ?", (other.id.bytes,))
        assert conn.execute(COUNT).fetchone() == (1,)
