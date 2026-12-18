"""Metadata schema 16: a device's state in two layers on SQLite (MIG-002, META-026, E.45 #2).

Migration 0016 moves the state that ``inventory.toml`` gave from vakr's own
state to the source layer, and sets vakr's own to Active, so the state that
counts stays the same. Devices of the API and of hirdir keep both states.
No version moves, the columns keep their order, the source layer takes
``ping``, and a second run changes nothing.

Dependencies:
    pytest; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_state_layers_schema.py
"""

import sqlite3
from pathlib import Path
from uuid import uuid7

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.sqlite_old_schema import filled_before, migrate_through
from tests.unit.adapters.sqlite.sqlite_testkit import raw_rows, raw_write
from vakr.adapters.sqlite.metadata import METADATA_FILE, metadata_migrations
from vakr.domain.enums import AdminState
from vakr.domain.source import HIRDIR, FromSource
from vakr.inventory.model import FILE_OWNER
from vakr.ports.metadata import MetadataUnitOfWork

STATES = "SELECT name, admin_state, own_admin_state, source_admin_state, version FROM device"


def _at_schema_15(db: Path) -> None:
    """Make a database at schema 15 with devices of every source in several states.

    Args:
        db: The file to create.

    Returns:
        None

    Raises:
        None
    """
    filed = [s.device(f"file-{state}", poll_address=f"f-{state}.example.net",
                      managed_by=FILE_OWNER, own_admin_state=state)
             for state in AdminState]  # fmt: skip
    api = [s.device(f"api-{state}", poll_address=f"a-{state}.example.net", own_admin_state=state)
           for state in (AdminState.PING, AdminState.MAINTENANCE)]  # fmt: skip
    theirs = s.device("hirdir-1", poll_address="h.example.net", managed_by=HIRDIR, hid=uuid7(),
                      own_admin_state=AdminState.PING,
                      from_source=FromSource(admin_state=AdminState.MAINTENANCE))  # fmt: skip

    def fill(uow: MetadataUnitOfWork) -> None:
        """Store the devices.

        Args:
            uow: The open unit of work.

        Returns:
            None

        Raises:
            None
        """
        for device in (*filed, *api, theirs):
            uow.devices.add(device)

    filled_before(db, "state_layers", fill, "device")


def test_mig002_state_layers_move_the_files_state_and_run_once(tmp_path: Path) -> None:
    """MIG-002, META-026, E.45 #2: the file's state moves aside; what counts and versions stay.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    _at_schema_15(db)
    before = {r[0]: r for r in raw_rows(db, STATES)}
    columns = raw_rows(db, "SELECT name FROM pragma_table_info('device')")

    applied = migrate_through(db, "state_layers")
    again = migrate_through(db, "state_layers")

    after = {r[0]: r for r in raw_rows(db, STATES)}
    assert applied == ("state_layers",)  # 0017 follows it
    assert again == ()
    for state in AdminState:
        name = f"file-{state}"
        assert before[name] == (name, state.value, state.value, None, 1)
        assert after[name] == (name, state.value, "enabled", state.value, 1)
    for name in ("api-ping", "api-maintenance", "hirdir-1"):
        assert after[name] == before[name]
    assert after["hirdir-1"] == ("hirdir-1", "ping", "ping", "maintenance", 1)
    assert raw_rows(db, "SELECT name FROM pragma_table_info('device')") == columns
    assert raw_rows(db, "SELECT name FROM sqlite_schema WHERE name LIKE '%0016%'") == []


def test_mig002_the_source_layer_takes_ping(tmp_path: Path) -> None:
    """MIG-002, E.45 #2: after 0016 the source layer may hold ping; an unknown word still fails.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    _at_schema_15(db)
    metadata_migrations(db).migrate()

    raw_write(db, "UPDATE device SET source_admin_state = 'ping' WHERE name = 'file-enabled'")

    assert raw_rows(db, "SELECT source_admin_state FROM device WHERE name = 'file-enabled'") == [
        ("ping",)
    ]
    with pytest.raises(sqlite3.IntegrityError):
        raw_write(db, "UPDATE device SET source_admin_state = 'paused' WHERE name = 'hirdir-1'")
