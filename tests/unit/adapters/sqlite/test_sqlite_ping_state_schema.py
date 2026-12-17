"""Metadata schema 15 (vakr's own state may be Ping) on SQLite (MIG-002, STATE-001, E.44 #8).

Migration 0013 gave both state columns a CHECK of four values. Migration
0015 lets vakr's own state hold ``ping``, and keeps hirdir's at four. Every
device keeps its states, its version and the order of its columns, and a
second run changes nothing.

Dependencies:
    pytest; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_ping_state_schema.py
"""

import sqlite3
from pathlib import Path
from uuid import uuid7

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.sqlite_old_schema import filled_before
from tests.unit.adapters.sqlite.sqlite_testkit import raw_rows, raw_write
from vakr.adapters.sqlite.metadata import METADATA_FILE, metadata_migrations
from vakr.domain.enums import AdminState
from vakr.domain.source import HIRDIR, FromSource
from vakr.ports.metadata import MetadataUnitOfWork

STATES = "SELECT name, admin_state, own_admin_state, source_admin_state, version FROM device"


def _at_schema_14(db: Path) -> None:
    """Make a database at schema 14 with a device in each of vakr's old states and one of hirdir's.

    Args:
        db: The file to create.

    Returns:
        None

    Raises:
        None
    """
    said = FromSource(admin_state=AdminState.DISABLED)
    devices = [
        s.device(f"edge-{state}", poll_address=f"{state}.example.net", own_admin_state=state)
        for state in (AdminState.ENABLED, AdminState.MAINTENANCE, AdminState.RETIRED)
    ]
    devices.append(
        s.device(
            "edge-hirdir",
            poll_address="hirdir.example.net",
            managed_by=HIRDIR,
            hid=uuid7(),
            own_admin_state=AdminState.MAINTENANCE,
            from_source=said,
        )
    )

    def fill(uow: MetadataUnitOfWork) -> None:
        """Store the devices.

        Args:
            uow: The open unit of work.

        Returns:
            None

        Raises:
            None
        """
        for device in devices:
            uow.devices.add(device)

    filled_before(db, "ping_state", fill, "device")


def test_mig002_ping_state_keeps_every_device_and_runs_once(tmp_path: Path) -> None:
    """MIG-002, E.44 #8: states, versions and column order stay; a second run changes nothing.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    _at_schema_14(db)
    before = raw_rows(db, f"{STATES} ORDER BY name")
    columns = raw_rows(db, "SELECT name FROM pragma_table_info('device')")

    applied = metadata_migrations(db).migrate()
    again = metadata_migrations(db).migrate()

    assert [m.name for m in applied] == ["ping_state"]
    assert again == ()
    assert raw_rows(db, f"{STATES} ORDER BY name") == before
    assert ("edge-hirdir", "disabled", "maintenance", "disabled", 1) in before
    assert raw_rows(db, "SELECT name FROM pragma_table_info('device')") == columns
    assert raw_rows(db, "SELECT name FROM sqlite_schema WHERE name LIKE '%0015%'") == []


def test_mig002_ping_is_vakrs_own_state_only(tmp_path: Path) -> None:
    """STATE-001, E.44 #4: vakr's own state takes ping; hirdir's keeps its four values.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    _at_schema_14(db)
    metadata_migrations(db).migrate()

    raw_write(db, "UPDATE device SET own_admin_state = 'ping' WHERE name = 'edge-enabled'")

    assert raw_rows(db, "SELECT own_admin_state FROM device WHERE name = 'edge-enabled'") == [
        ("ping",)
    ]
    with pytest.raises(sqlite3.IntegrityError):
        raw_write(db, "UPDATE device SET source_admin_state = 'ping' WHERE name = 'edge-hirdir'")
    with pytest.raises(sqlite3.IntegrityError):
        raw_write(db, "UPDATE device SET own_admin_state = 'paused' WHERE name = 'edge-enabled'")
