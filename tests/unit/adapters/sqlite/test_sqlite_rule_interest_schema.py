"""Metadata schema 23: the tier that rules give an interface, on SQLite (META-012, MIG-002, E.52).

Dependencies:
    pytest, sqlite3; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_rule_interest_schema.py
"""

import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.sqlite_old_schema import copy_rows, database_before
from tests.unit.adapters.sqlite.sqlite_testkit import migrated_store, raw_rows, raw_write
from vakr.adapters.sqlite.metadata import (
    METADATA_FILE,
    SqliteMetadataStore,
    metadata_migrations,
    sqlite_uow_factory,
)
from vakr.domain.enums import InterestClass
from vakr.domain.errors import ValidationError
from vakr.domain.interest import FromDescription
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.ownership import API_MANAGED

READ = "SELECT interest, interest_mark, keyword_interest, rule_interest FROM interface"


def test_mig002_the_rule_column_starts_empty_and_no_version_moves(tmp_path: Path) -> None:
    """MIG-002, E.52 #21: every interface keeps its row and version; a second run does nothing.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    current, db = tmp_path / "current.db", tmp_path / METADATA_FILE
    device = s.device(tags=frozenset(), groups=frozenset())
    iface = s.interface(device.id, from_description=FromDescription(InterestClass.PRIMARY))
    store = migrated_store(current)
    with sqlite_uow_factory(store)() as uow:
        uow.devices.add(device)
        uow.interfaces.add(iface)
        uow.commit()
    store.close()
    database_before(db, "rule_interest")
    copy_rows(current, db, "device", "interface")
    applied = metadata_migrations(db).migrate()
    assert [m.name for m in applied][:1] == ["rule_interest"]
    assert list(metadata_migrations(db).migrate()) == []
    upgraded = SqliteMetadataStore(db)
    with sqlite_uow_factory(upgraded)() as uow:
        assert uow.interfaces.get(iface.id) == iface
    upgraded.close()
    assert raw_rows(db, READ) == [("primary", None, "primary", None)]


def test_meta012_the_stored_tier_follows_the_rule_after_a_mark_and_a_keyword(
    tmp_path: Path,
) -> None:
    """META-012, E.52 #20: ``interest`` holds the tier that counts; an owner can't set a rule's.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    store = migrated_store(db)
    device = s.device(tags=frozenset(), groups=frozenset())
    iface = s.interface(device.id)
    with sqlite_uow_factory(store)() as uow:
        uow.devices.add(device)
        iface = uow.interfaces.add(iface)
        ruled = uow.interfaces.update_observed(replace(iface, rule_interest=InterestClass.HIGH))
        uow.commit()
    assert raw_rows(db, READ) == [("high", None, None, "high")]
    with sqlite_uow_factory(store)() as uow:
        keyword = FromDescription(InterestClass.SECONDARY)
        said = uow.interfaces.update_observed(replace(ruled, from_description=keyword))
        uow.commit()
    assert raw_rows(db, READ) == [("secondary", None, "secondary", "high")]  # a keyword first
    with sqlite_uow_factory(store)() as uow:
        marked = InterfaceAnnotation(interest=InterestClass.PRIMARY)
        uow.interfaces.update(replace(said, annotation=marked), writer=API_MANAGED)
        uow.commit()
    assert raw_rows(db, READ) == [("primary", "primary", "secondary", "high")]  # the mark wins
    with sqlite_uow_factory(store)() as uow:
        stored = uow.interfaces.get(iface.id)
        assert stored is not None
        cleared = replace(stored, rule_interest=None)
        with pytest.raises(ValidationError):  # an observed field: only update_observed writes it
            uow.interfaces.update(cleared, writer=API_MANAGED)
    with pytest.raises(sqlite3.IntegrityError):  # a rule never ignores (E.48 #20)
        raw_write(db, "UPDATE interface SET rule_interest = 'ignored'", ())
    store.close()
