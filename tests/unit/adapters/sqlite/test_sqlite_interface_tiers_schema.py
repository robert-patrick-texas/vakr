"""Metadata schema 12 (three tiers of interfaces) on SQLite (META-011, MIG-002, E.42 #10).

Until schema 11 ``interest`` was ``primary`` for High priority and
``secondary`` for every other interface, marked or not. Migration 0012
keeps today's marks High priority and turns ``secondary`` into "not
marked", so that a description keyword can count.

Dependencies:
    pytest, sqlite3; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_interface_tiers_schema.py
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
from vakr.domain.interest import FromDescription
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.ownership import API_MANAGED


def test_mig002_marks_stay_high_priority_and_the_rest_is_not_marked(tmp_path: Path) -> None:
    """MIG-002, E.42 #10: primary becomes high, secondary not marked; no version moves.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    current, db = tmp_path / "current.db", tmp_path / METADATA_FILE
    device = s.device(tags=frozenset(), groups=frozenset())
    wan = InterfaceAnnotation(is_wan_circuit=True, carrier="Example")
    marked, plain = s.interface(device.id, "Gi0/0"), s.interface(device.id, "Gi0/1", annotation=wan)
    store = migrated_store(current)
    with sqlite_uow_factory(store)() as uow:
        uow.devices.add(device)
        uow.interfaces.add(marked)
        uow.interfaces.add(plain)
        uow.commit()
    store.close()
    database_before(db, "interface_tiers")
    copy_rows(current, db, "device", "interface")
    raw_write(db, "UPDATE interface SET interest = 'primary' WHERE id = ?", (marked.id.bytes,))
    assert raw_rows(db, "SELECT DISTINCT interest FROM interface ORDER BY 1") == [
        ("primary",), ("secondary",)]  # fmt: skip

    applied = metadata_migrations(db).migrate()

    assert next(m.name for m in applied) == "interface_tiers"
    upgraded = SqliteMetadataStore(db)
    with sqlite_uow_factory(upgraded)() as uow:
        found = uow.interfaces.get(marked.id)
        assert uow.interfaces.get(plain.id) == plain  # not marked, its other fields kept
    upgraded.close()
    assert found is not None
    assert found.annotation == InterfaceAnnotation(interest=InterestClass.HIGH)
    assert (found.interest, found.from_description) == (InterestClass.HIGH, FromDescription())
    assert found.version == 1  # nothing re-planned


def test_db001_interest_holds_the_tier_that_counts(tmp_path: Path) -> None:
    """E.42: each write works the column out again, whichever side changed.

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
    said = FromDescription(InterestClass.PRIMARY, is_wan_circuit=True)
    iface = s.interface(device.id, from_description=said)
    with sqlite_uow_factory(store)() as uow:
        uow.devices.add(device)
        uow.interfaces.add(iface)
        uow.commit()
    read = ("SELECT interest, interest_mark, keyword_interest, keyword_sticky, "
            "keyword_wan_circuit FROM interface")  # fmt: skip
    assert raw_rows(db, read) == [("primary", None, "primary", 0, 1)]
    marked = replace(iface, annotation=InterfaceAnnotation(interest=InterestClass.SECONDARY))
    with sqlite_uow_factory(store)() as uow:
        marked = uow.interfaces.update(marked, writer=API_MANAGED)  # a person marks it Other
        uow.commit()
    assert raw_rows(db, read) == [("secondary", "secondary", "primary", 0, 1)]
    with sqlite_uow_factory(store)() as uow:
        bare = uow.interfaces.update(
            replace(marked, annotation=InterfaceAnnotation()), writer=API_MANAGED
        )
        uow.commit()
    assert raw_rows(db, read) == [("primary", None, "primary", 0, 1)]  # the mark is gone
    with sqlite_uow_factory(store)() as uow:  # the description lost its keyword
        uow.interfaces.update_observed(replace(bare, from_description=FromDescription()))
        uow.commit()
    assert raw_rows(db, read) == [("secondary", None, None, 0, 0)]
    with pytest.raises(sqlite3.IntegrityError):  # the schema refuses it too (E.42 #3)
        raw_write(db, "UPDATE interface SET keyword_interest = 'high'", ())
    store.close()
