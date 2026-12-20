"""Metadata schema 20 (description keywords in the database) on SQLite (MIG-002, META-012, E.48).

Migration 0020 adds ``description_keyword``, lets ``keyword_interest`` hold
``ignored``, and adds the mark ``not_wan_circuit``. Every interface keeps its
keyword tier, its tier and its version, and a second run changes nothing.

Dependencies:
    pytest; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_keywords_schema.py
"""

import sqlite3
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.sqlite_old_schema import filled_before, migrate_through
from tests.unit.adapters.sqlite.sqlite_testkit import raw_rows, raw_write
from vakr.adapters.sqlite.metadata import METADATA_FILE
from vakr.domain.enums import InterestClass
from vakr.domain.interest import FromDescription
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.ports.metadata import MetadataUnitOfWork

TIERS = ("SELECT if_name, interest, interest_mark, keyword_interest, keyword_wan_circuit, version "
         "FROM interface ORDER BY if_name")  # fmt: skip
KEYWORD = ("INSERT INTO description_keyword (id, text, match_kind, match_case, interest, tag, "
           "wan_circuit, sticky, created_at, updated_at, version) "
           "VALUES (randomblob(16), ?, ?, ?, ?, ?, ?, 0, 0, 0, 1)")  # fmt: skip


def _before_0020(db: Path) -> None:
    """Make a database at schema 19 with interfaces that keywords and marks put in each tier.

    Args:
        db: The file to create.

    Returns:
        None

    Raises:
        None
    """

    def fill(uow: MetadataUnitOfWork) -> None:
        """Store a device and three interfaces.

        Args:
            uow: The open unit of work.

        Returns:
            None

        Raises:
            None
        """
        device = uow.devices.add(s.device("edge1", poll_address="edge1.example.net"))
        said = (FromDescription(InterestClass.PRIMARY, is_wan_circuit=True),
                FromDescription(InterestClass.SECONDARY), FromDescription())  # fmt: skip
        marks = (None, InterestClass.HIGH, None)
        for n, (tier, mark) in enumerate(zip(said, marks, strict=True)):
            uow.interfaces.add(s.interface(device.id, f"Gi0/0/{n}", if_index=n + 1,
                                           annotation=InterfaceAnnotation(interest=mark),
                                           from_description=tier))  # fmt: skip

    filled_before(db, "description_keywords", fill, "device", "interface")


def test_mig002_keywords_keep_every_tier_and_run_once(tmp_path: Path) -> None:
    """MIG-002, E.48: keyword tiers, tiers and versions stay; a second run changes nothing.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    _before_0020(db)
    before = raw_rows(db, TIERS)

    applied = migrate_through(db, "description_keywords")
    again = migrate_through(db, "description_keywords")

    assert applied == ("description_keywords",)
    assert again == ()
    assert raw_rows(db, TIERS) == before
    assert before == [("Gi0/0/0", "primary", None, "primary", 1, 1),
                      ("Gi0/0/1", "high", "high", "secondary", 0, 1),
                      ("Gi0/0/2", "secondary", None, None, 0, 1)]  # fmt: skip
    assert raw_rows(db, "SELECT count(*), sum(not_wan_circuit) FROM interface") == [(3, 0)]
    assert raw_rows(db, "SELECT count(*) FROM description_keyword") == [(0,)]
    assert raw_rows(db, "SELECT name FROM sqlite_schema WHERE name LIKE '%0020%'") == []


def test_mig002_a_keyword_may_ignore_and_the_store_checks_its_rows(tmp_path: Path) -> None:
    """META-012, E.48: ``keyword_interest`` takes ``ignored``; the table refuses a bad keyword.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    _before_0020(db)
    migrate_through(db, "description_keywords")

    raw_write(db, "UPDATE interface SET keyword_interest = 'ignored' WHERE if_name = 'Gi0/0/2'")
    raw_write(db, KEYWORD, ("shutdown", "contains", 0, "ignored", None, 0))

    assert raw_rows(db, "SELECT keyword_interest FROM interface WHERE if_name = 'Gi0/0/2'") == [
        ("ignored",)]  # fmt: skip
    bad = (("x", "glob", 0, "primary", None, 0), ("x", "pattern", 1, "primary", None, 0),
           ("y", "word", 0, None, None, 0), ("shutdown", "contains", 0, "primary", None, 0),
           ("z", "word", 0, "high", None, 0))  # fmt: skip
    for row in bad:
        with pytest.raises(sqlite3.IntegrityError):
            raw_write(db, KEYWORD, row)
    with pytest.raises(sqlite3.IntegrityError):
        raw_write(db, "UPDATE interface SET keyword_interest = 'high'")
