"""Metadata schema 21 (a cancelled rediscovery) on SQLite (MIG-002, DISC-003, E.49).

Migration 0021 rebuilds the operation table with a CHECK that lets an
operation end ``cancelled``. Every operation keeps its state, its result, its
error and its version; a second run changes nothing; ``cancelled`` is final.

Dependencies:
    pytest, sqlite3; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_operation_cancelled_schema.py
"""

import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_metadata_operations import operation
from tests.contract.contract_samples import T0
from tests.unit.adapters.sqlite.sqlite_old_schema import filled_before, migrate_through
from tests.unit.adapters.sqlite.sqlite_testkit import raw_rows, raw_write
from vakr.adapters.sqlite.metadata import METADATA_FILE
from vakr.domain.operations import OperationResult
from vakr.ports.metadata import MetadataUnitOfWork

ROWS = "SELECT hex(id), state, interfaces, error, version FROM operation ORDER BY state"


def test_mig002_operation_cancelled_keeps_every_row_and_runs_once(tmp_path: Path) -> None:
    """MIG-002, E.49: rows stay as they were; a second run changes nothing; the CHECK widens.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """

    def fill(uow: MetadataUnitOfWork) -> None:
        """Store an operation in each state before E.49: queued, running, done, failed, expired.

        Args:
            uow: The open unit of work.

        Returns:
            None

        Raises:
            None
        """
        one, two, three, four, five = (s.device(f"r{n}", poll_address=f"192.0.2.{n}")
                                       for n in (1, 2, 3, 4, 5))  # fmt: skip
        east = s.collector()
        for record in (one, two, three, four, five):
            uow.devices.add(record)
        uow.collectors.add(east)
        uow.operations.add(operation(one.id))
        later = T0 + timedelta(seconds=5)
        uow.operations.add(operation(two.id, 1).claimed(east.id, later).succeeded(
            later, OperationResult(24)))  # fmt: skip
        uow.operations.add(operation(three.id, 2).expired(later, "no collector"))
        uow.operations.add(operation(four.id, 3).claimed(east.id, later))
        uow.operations.add(operation(five.id, 4).claimed(east.id, later).failed(later, "timeout"))

    db = tmp_path / METADATA_FILE
    filled_before(db, "operation_cancelled", fill, "device", "collector", "operation")
    before = raw_rows(db, ROWS)

    assert migrate_through(db, "operation_cancelled") == ("operation_cancelled",)
    assert migrate_through(db, "operation_cancelled") == ()
    assert raw_rows(db, ROWS) == before
    assert [r[1] for r in before] == ["expired", "failed", "queued", "running", "succeeded"]
    assert raw_rows(db, "SELECT name FROM sqlite_schema WHERE name LIKE '%0021%'") == []
    raw_write(db, "UPDATE operation SET state = 'cancelled', finished_at = 1, error = 'by x', "
                  "version = version + 1 WHERE state = 'queued'")  # fmt: skip
    with pytest.raises(sqlite3.IntegrityError, match="never changes"):
        raw_write(db, "UPDATE operation SET error = 'other' WHERE state = 'cancelled'")
    with pytest.raises(sqlite3.IntegrityError):
        raw_write(db, "UPDATE operation SET state = 'paused' WHERE state = 'succeeded'")
