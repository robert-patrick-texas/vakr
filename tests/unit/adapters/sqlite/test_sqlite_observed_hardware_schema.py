"""Metadata schema 18 (observed hardware and object sets) on SQLite (MIG-002, ADR-038, E.46).

Migration 0018 adds hirdir's declared hardware to the device table and the
three tables of the object-set store. Every device keeps its row and its
version, a second run changes nothing, and the new columns start empty. Each
read keeps the device's address and hirdir key (E.46 #59).

Dependencies:
    pytest; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_observed_hardware_schema.py
"""

import sqlite3
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.sqlite_old_schema import filled_before
from tests.unit.adapters.sqlite.sqlite_testkit import raw_rows, raw_write
from vakr.adapters.sqlite.metadata import METADATA_FILE, metadata_migrations
from vakr.ports.metadata import MetadataUnitOfWork

DEVICES = "SELECT name, version, admin_state, form FROM device ORDER BY name"
DECLARED = ("SELECT declared_vendor, declared_pid, catalog_entry_hid, expected_members, "
            "declared_members FROM device")  # fmt: skip


def _before_0018(db: Path) -> None:
    """Make a database at the schema before 0018 with two devices.

    Args:
        db: The file to create.

    Returns:
        None

    Raises:
        None
    """

    def fill(uow: MetadataUnitOfWork) -> None:
        """Store two devices.

        Args:
            uow: The open unit of work.

        Returns:
            None

        Raises:
            None
        """
        uow.devices.add(s.device("stack-1", poll_address="stack-1.example.net"))
        uow.devices.add(s.device("rtr-1", poll_address="192.0.2.1"))

    filled_before(db, "observed_hardware", fill, "device")


def test_mig002_observed_hardware_keeps_every_device_and_runs_once(tmp_path: Path) -> None:
    """MIG-002, ADR-038: devices and versions stay; the new columns are empty; once only.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    _before_0018(db)
    before = raw_rows(db, DEVICES)

    applied = metadata_migrations(db).migrate()
    again = metadata_migrations(db).migrate()

    assert [m.name for m in applied] == ["observed_hardware", "model_catalog",
                                         "description_keywords", "operation_cancelled",
                                         "lifecycle_transitions", "rule_interest",
                                         "site_order", "collector_choice"]  # fmt: skip
    assert again == ()
    assert raw_rows(db, DEVICES) == before
    assert len(before) == 2
    assert raw_rows(db, DECLARED) == [(None, None, None, None, None)] * 2
    for table in ("inventory_read", "inventory_value", "inventory_change"):
        assert raw_rows(db, f"SELECT count(*) FROM {table}") == [(0,)]  # noqa: S608
    # Each read keeps the device's address and hirdir key when it began (E.46 #59).
    columns = [r[0] for r in raw_rows(db, "SELECT name FROM pragma_table_info('inventory_read')")]
    assert columns[-2:] == ["poll_address", "hid"]


def test_e46_the_store_refuses_what_breaks_its_bounds(tmp_path: Path) -> None:
    """E.46, DISC-008: the columns' checks hold even for a write outside the adapter.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    _before_0018(db)
    metadata_migrations(db).migrate()
    with pytest.raises(sqlite3.IntegrityError):
        raw_write(db, "UPDATE device SET expected_members = 0")
    with pytest.raises(sqlite3.IntegrityError):
        raw_write(db, "UPDATE device SET declared_members = '{}'")
    read = ("INSERT INTO inventory_read SELECT id, 'system', 0, {}, '', '', {}, {} "
            "FROM device LIMIT 1")  # fmt: skip
    for wrong in (("'odd'", "NULL", "NULL"), ("'complete'", "''", "NULL"),
                  ("'complete'", "NULL", "zeroblob(15)")):  # fmt: skip
        with pytest.raises(sqlite3.IntegrityError):
            raw_write(db, read.format(*wrong))
    raw_write(db, read.format("'complete'", "'192.0.2.1'", "zeroblob(16)"))
    with pytest.raises(sqlite3.IntegrityError):
        raw_write(db, "INSERT INTO inventory_value SELECT device_id, 'system', 'sys_name', '0', "
                      "printf('%.*c', 1025, 'x'), 0 FROM inventory_read")  # fmt: skip
