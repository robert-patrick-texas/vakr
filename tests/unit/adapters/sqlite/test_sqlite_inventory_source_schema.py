"""Metadata schema 13 (the fields of an inventory source) on SQLite (META-016, META-021, MIG-002).

Until schema 12 a device had one state, which vakr alone set. Migration 0013
makes it vakr's own, beside the state that a source gives, and adds the keys
and the fields that only a source fills, all empty (E.43).

Dependencies:
    pytest, sqlite3; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_inventory_source_schema.py
"""

import sqlite3
from dataclasses import replace
from pathlib import Path
from uuid import uuid7

import pytest

from tests.contract import contract_samples as s
from tests.unit.adapters.sqlite.sqlite_old_schema import filled_before
from tests.unit.adapters.sqlite.sqlite_testkit import migrated_store, raw_rows, raw_write
from vakr.adapters.sqlite.metadata import (
    METADATA_FILE,
    SqliteMetadataStore,
    metadata_migrations,
    sqlite_uow_factory,
)
from vakr.domain.enums import AdminState
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.source import HIRDIR, FromSource
from vakr.ports.metadata import MetadataUnitOfWork


def test_mig002_a_devices_state_becomes_vakrs_own(tmp_path: Path) -> None:
    """MIG-002, E.43 #21: every state stays, as vakr's own; no key is made, no version moves.

    Args:
        tmp_path: Directory for the databases.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    devices = [
        s.device(f"core-{state}", poll_address=f"{state}.example.net", own_admin_state=state)
        for state in sorted(frozenset(AdminState) - {AdminState.PING})
    ]  # ping came with schema 15 (E.44)
    circuit = InterfaceAnnotation(carrier="Example", circuit_type="mpls", down_bps=10**8,
                                  up_bps=10**7)  # fmt: skip
    port, site = s.interface(devices[0].id, annotation=circuit), s.site()

    def fill(uow: MetadataUnitOfWork) -> None:
        """Store one device in each state, an interface with a typed circuit, and a site.

        Args:
            uow: The open unit of work.

        Returns:
            None

        Raises:
            None
        """
        uow.sites.add(site)
        for device in devices:
            uow.devices.add(device)
        uow.interfaces.add(port)

    filled_before(db, "inventory_source", fill, "site", "device", "interface")

    applied = metadata_migrations(db).migrate()

    assert next(m.name for m in applied) == "inventory_source"
    upgraded = SqliteMetadataStore(db)
    with sqlite_uow_factory(upgraded)() as uow:
        assert [uow.devices.get(d.id) for d in devices] == devices
        assert (uow.interfaces.get(port.id), uow.sites.get(site.id)) == (port, site)
    upgraded.close()
    assert raw_rows(db, "SELECT count(*) FROM device WHERE source_admin_state IS NOT NULL "
                        "OR hid IS NOT NULL OR version <> 1") == [(0,)]  # fmt: skip


def test_db001_admin_state_holds_the_state_that_counts(tmp_path: Path) -> None:
    """E.43 #21: each write works the column out again, whichever side changed.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    store = migrated_store(db)
    device = s.device(managed_by=HIRDIR, hid=uuid7(), own_admin_state=AdminState.MAINTENANCE)
    read = "SELECT admin_state, own_admin_state, source_admin_state FROM device"
    with sqlite_uow_factory(store)() as uow:
        uow.devices.add(device)
        uow.commit()
    assert raw_rows(db, read) == [("maintenance", "maintenance", None)]
    for said, counts in ((AdminState.ENABLED, "maintenance"), (AdminState.DISABLED, "disabled"),
                         (AdminState.RETIRED, "retired")):  # fmt: skip
        with sqlite_uow_factory(store)() as uow:
            now = replace(device, from_source=FromSource(admin_state=said))
            device = uow.devices.update(now, writer=HIRDIR)
            uow.commit()
        assert raw_rows(db, read) == [(counts, "maintenance", said.value)]
    store.close()


@pytest.mark.parametrize(
    "damage",
    [
        "UPDATE device SET hid = x'00'",
        "UPDATE device SET own_admin_state = 'paused'",
        "UPDATE device SET source_admin_state = 'paused'",
        "UPDATE device SET form = 'rack'",
    ],
)
def test_db001_the_schema_refuses_a_value_that_no_record_has(tmp_path: Path, damage: str) -> None:
    """DB-001: a key is 16 bytes, and a state and a form are of their lists.

    Args:
        tmp_path: Directory for the database.
        damage: A statement that breaks a rule.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    store = migrated_store(db)
    with sqlite_uow_factory(store)() as uow:
        uow.devices.add(s.device())
        uow.commit()
    store.close()
    with pytest.raises(sqlite3.IntegrityError):
        raw_write(db, damage)
