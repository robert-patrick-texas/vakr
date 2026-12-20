"""Metadata schema 17 (an interface may be Ignored) on SQLite (MIG-002, META-011, E.45 #17).

Migration 0012 gave ``interest_mark`` a CHECK of three tiers. Migration 0017
lets it hold ``ignored``, and leaves ``keyword_interest`` at two values, since
a keyword never ignores. Every interface keeps its mark, its tier and its
version, and a second run changes nothing.

Dependencies:
    pytest; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_ignored_tier_schema.py
"""

import sqlite3
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.sqlite_old_schema import filled_before, migrate_through
from tests.unit.adapters.sqlite.sqlite_testkit import raw_rows, raw_write
from vakr.adapters.sqlite.metadata import METADATA_FILE
from vakr.domain.enums import InterestClass
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.ports.metadata import MetadataUnitOfWork

MARKS = "SELECT if_name, interest, interest_mark, version FROM interface ORDER BY if_name"


def _before_0017(db: Path) -> None:
    """Make a database at the schema before 0017 with an interface of each mark.

    Args:
        db: The file to create.

    Returns:
        None

    Raises:
        None
    """

    def fill(uow: MetadataUnitOfWork) -> None:
        """Store a device and four interfaces.

        Args:
            uow: The open unit of work.

        Returns:
            None

        Raises:
            None
        """
        device = uow.devices.add(s.device("edge1", poll_address="edge1.example.net"))
        marks = (InterestClass.HIGH, InterestClass.PRIMARY, InterestClass.SECONDARY, None)
        for n, mark in enumerate(marks):
            note = InterfaceAnnotation(interest=mark)
            uow.interfaces.add(
                s.interface(device.id, f"Gi0/0/{n}", if_index=n + 1, annotation=note)
            )

    filled_before(db, "ignored_tier", fill, "device", "interface")


def test_mig002_ignored_tier_keeps_every_mark_and_runs_once(tmp_path: Path) -> None:
    """MIG-002, E.45 #17: marks, tiers and versions stay; a second run changes nothing.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    _before_0017(db)
    before = raw_rows(db, MARKS)

    applied = migrate_through(db, "ignored_tier")
    again = migrate_through(db, "ignored_tier")

    assert applied == ("ignored_tier",)  # 0018 follows it
    assert again == ()
    assert raw_rows(db, MARKS) == before
    assert before == [("Gi0/0/0", "high", "high", 1), ("Gi0/0/1", "primary", "primary", 1),
                      ("Gi0/0/2", "secondary", "secondary", 1),
                      ("Gi0/0/3", "secondary", None, 1)]  # fmt: skip
    assert raw_rows(db, "SELECT name FROM sqlite_schema WHERE name LIKE '%0017%'") == []


def test_mig002_only_a_mark_can_be_ignored(tmp_path: Path) -> None:
    """META-011, E.45 #17: at schema 17 the mark takes ``ignored``; a keyword's tier refuses it.

    Schema 20 lets a keyword's tier take it too (E.48); see ``test_sqlite_keywords_schema``.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    _before_0017(db)
    migrate_through(db, "ignored_tier")

    raw_write(db, "UPDATE interface SET interest_mark = 'ignored', interest = 'ignored' "
                  "WHERE if_name = 'Gi0/0/3'")  # fmt: skip

    assert raw_rows(db, "SELECT interest_mark FROM interface WHERE if_name = 'Gi0/0/3'") == [
        ("ignored",)]  # fmt: skip
    with pytest.raises(sqlite3.IntegrityError):
        raw_write(db, "UPDATE interface SET keyword_interest = 'ignored'")
    with pytest.raises(sqlite3.IntegrityError):
        raw_write(db, "UPDATE interface SET interest_mark = 'muted'")
