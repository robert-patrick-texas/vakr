"""Metadata schema 25: the choice of a collector, and the check on demand (MIG-002, E.83).

A database of the release before gets an empty column on its devices, and the
operation table again with a second kind. Every device and every operation
keeps its row and its version, so no collector plans anything again.

Dependencies:
    pytest, sqlite3; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_collector_choice_schema.py
"""

import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_metadata_operations import RESULT, operation
from tests.contract.contract_samples import T0
from tests.unit.adapters.sqlite.sqlite_old_schema import filled_before, migrate_through
from tests.unit.adapters.sqlite.sqlite_testkit import raw_rows, raw_write
from vakr.adapters.sqlite.metadata import METADATA_FILE
from vakr.ports.metadata import MetadataUnitOfWork

NAME = "collector_choice"
GUARDS = ("SELECT name FROM sqlite_schema WHERE type IN ('index', 'trigger') "
          "AND tbl_name = 'operation' ORDER BY name")  # fmt: skip
DEVICES = "SELECT * FROM device ORDER BY id"
OPERATIONS = "SELECT * FROM operation ORDER BY id"


def _old_database(db: Path) -> None:
    """Create a database at the schema before 0025, with an operation in every state.

    Args:
        db: The file to create.

    Returns:
        None

    Raises:
        None
    """
    later = T0 + timedelta(seconds=5)

    def fill(uow: MetadataUnitOfWork) -> None:
        """Store six devices, each with one operation.

        Args:
            uow: The open unit of work.

        Returns:
            None

        Raises:
            None
        """
        east = s.collector()
        uow.collectors.add(east)
        ids = []
        for n in range(6):
            device = s.device(f"r{n}", poll_address=f"192.0.2.{n + 1}")
            uow.devices.add(device)
            ids.append(device.id)
        ops = [operation(i, n) for n, i in enumerate(ids)]
        for op in (ops[0], ops[1].claimed(east.id, later), ops[2].expired(later, "nobody"),
                   ops[3].claimed(east.id, later).succeeded(later, RESULT),
                   ops[4].claimed(east.id, later).failed(later, "timeout"),
                   ops[5].cancelled(later, "alice")):  # fmt: skip
            uow.operations.add(op)

    filled_before(db, NAME, fill, "device", "collector", "operation")
    raw_write(db, "UPDATE device SET version = 7 WHERE name = 'r3'")


def test_mig002_every_device_and_operation_keeps_its_row(tmp_path: Path) -> None:
    """MIG-002, E.83: each value stays, the new columns are empty, a second run changes nothing.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    _old_database(db)
    before, guards = (raw_rows(db, DEVICES), raw_rows(db, OPERATIONS)), raw_rows(db, GUARDS)

    assert migrate_through(db, NAME) == (NAME,)
    assert migrate_through(db, NAME) == ()
    after = raw_rows(db, DEVICES), raw_rows(db, OPERATIONS)
    assert [tuple(r) for r in after[0]] == [(*r, None) for r in before[0]]
    assert [tuple(r) for r in after[1]] == [(*r, None, None) for r in before[1]]
    assert len(before[1]) == 6
    assert raw_rows(db, GUARDS) == guards
    assert raw_rows(db, "SELECT name FROM sqlite_schema WHERE name LIKE '%aside%'") == []


def test_mpos009_the_new_columns_refuse_what_is_no_list(tmp_path: Path) -> None:
    """E.83: a choice and an answer are JSON lists, a kind is known, and a finished row is final.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    _old_database(db)
    migrate_through(db, NAME)
    raw_write(db, "UPDATE device SET collector_choices = '[]' WHERE name = 'r1'")
    raw_write(db, "UPDATE operation SET kind = 'check' WHERE state = 'queued'")
    refused = (
        "UPDATE device SET collector_choices = '{}'",
        "UPDATE device SET collector_choices = 'west'",
        "UPDATE operation SET answer = '{}' WHERE state = 'queued'",
        "UPDATE operation SET kind = 'reboot' WHERE state = 'queued'",
        "UPDATE operation SET error = 'other' WHERE state = 'cancelled'",
    )
    for sql in refused:
        with pytest.raises(sqlite3.Error):
            raw_write(db, sql)
