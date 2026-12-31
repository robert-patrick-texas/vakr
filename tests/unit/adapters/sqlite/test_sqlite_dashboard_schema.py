"""The dashboards schema on SQLite: upgrade with data intact, widget-schema upgrades on read.

A database from before custom dashboards gains the empty ``dashboard`` table
with its records intact (MIG-002). Stored widgets carry the schema that
wrote them: an older one is upgraded when read and the next write stores
the current one; a newer one is refused as damaged-for-this-release rather
than guessed at (DASH-007).

Dependencies:
    pytest; the SQLite metadata adapter; tests.contract samples.

Example:
    $ uv run pytest tests/unit/adapters/sqlite/test_sqlite_dashboard_schema.py
"""

import json
from dataclasses import replace
from datetime import UTC
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from tests.contract import contract_auth_samples as a
from tests.contract import contract_samples as s
from tests.contract.contract_dashboards import dashboard, every_section
from tests.unit.adapters.sqlite.sqlite_old_schema import filled_before
from tests.unit.adapters.sqlite.sqlite_testkit import manager, migrated_store, raw_rows, raw_write
from vakr.adapters.sqlite.metadata import (
    METADATA_FILE,
    SqliteMetadataStore,
    metadata_migrations,
    sqlite_uow_factory,
)
from vakr.domain import dashboards
from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.dashboard_kinds import SectionKind
from vakr.domain.dashboard_widgets import (
    DeviceCriteria,
    DeviceSelection,
    InterfaceCriteria,
    InterfaceSelection,
    PinnedInterfaces,
    RankingKind,
    RankingWidget,
)
from vakr.domain.dashboards import WIDGET_SCHEMA, UnreadableDashboard
from vakr.domain.enums import InterestClass
from vakr.domain.errors import StorageError
from vakr.domain.ids import InterfaceId, SiteId
from vakr.ports.metadata import MetadataUnitOfWork


def test_mig002_a_database_before_dashboards_upgrades_with_data(tmp_path: Path) -> None:
    """MIG-002: records survive; the dashboard table starts empty and is not collection data.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    device, user = s.device(), a.user()

    def fill(uow: MetadataUnitOfWork) -> None:
        """Store one device and one account.

        Args:
            uow: The open unit of work.

        Returns:
            None

        Raises:
            None
        """
        uow.devices.add(device)
        uow.users.add(user)

    filled_before(db, "dashboards", fill, "device", "local_user")
    applied = metadata_migrations(db).migrate()
    assert next(m.name for m in applied) == "dashboards"  # later schemas follow it
    upgraded = SqliteMetadataStore(db)
    with sqlite_uow_factory(upgraded)() as uow:
        assert uow.devices.get(device.id) == device
        assert uow.users.get(user.id) == user
        counter = uow.change_counter()
        assert uow.dashboards.count() == 0
        uow.dashboards.add(dashboard())
        uow.commit()
    with sqlite_uow_factory(upgraded)() as uow:
        assert uow.change_counter() == counter
    upgraded.close()


def test_dash007_older_widgets_are_upgraded_on_read_and_rewritten_current(tmp_path: Path) -> None:
    """DASH-007, E.41, E.42 #13, E.61 #3: schema 1 opens with its filters; a save stores today's.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    store = migrated_store(db)
    noc = dashboard()
    with sqlite_uow_factory(store)() as uow:
        uow.dashboards.add(noc)
        uow.commit()
    ((text,),) = raw_rows(db, "SELECT widgets FROM dashboard")
    assert '"carrier":"Lumen"' in text
    assert '"interest":"high"' in text
    array = json.dumps(json.loads(text)["widgets"])  # up to schema 3 the array stood alone
    old = array.replace('"carrier":', '"provider":').replace('"high"', '"primary"')
    raw_write(db, "UPDATE dashboard SET widget_schema = 1, widgets = ?", (old,))
    with sqlite_uow_factory(store)() as uow:
        assert uow.dashboards.get(noc.id) == noc
    assert raw_rows(db, "SELECT widget_schema, widgets FROM dashboard") == [(1, old)]
    with sqlite_uow_factory(store)() as uow:
        uow.dashboards.update(replace(noc, description="rewritten"))
        uow.commit()
    assert raw_rows(db, "SELECT widget_schema, widgets FROM dashboard") == [
        (WIDGET_SCHEMA, text)]  # fmt: skip
    store.close()


SITE_ID, PORT_ID = "0190a3c4-0000-7000-8000-000000000001", "0190a3c4-0000-7000-8000-000000000002"


def stored_widgets(schema: int) -> list[dict[str, Any]]:
    """Return the widgets of one dashboard as a release with this schema wrote them.

    Args:
        schema: 1, 2 or 3.

    Returns:
        list[dict[str, Any]]: One widget of each of the four kinds.

    Raises:
        None
    """
    carrier = "provider" if schema == 1 else "carrier"
    high = "high" if schema == 3 else "primary"
    return [
        {"kind": "pinned_interfaces", "title": "Uplinks", "interfaces": [PORT_ID],
         "graphs": False},
        {"kind": "interface_selection", "title": "WAN", "limit": 40,
         "criteria": {"site_id": SITE_ID, carrier: "Example ISP", "interest": high}},
        {"kind": "device_selection", "title": "Core", "criteria": {"site_id": SITE_ID},
         "limit": 25},
        {"kind": "ranking", "title": "Busiest", "ranking": "errors", "window": "6h", "limit": 5,
         "criteria": {"wan_only": True}},
    ]  # fmt: skip


@pytest.mark.parametrize("schema", [1, 2, 3])
def test_dash007_a_dashboard_of_every_older_schema_opens_as_it_was(
    tmp_path: Path, schema: int
) -> None:
    """DASH-007, E.61 #3: schemas 1, 2 and 3 read as the same page about a set of devices.

    Schema 3 is that of the last release before custom pages. A page from it can hold these
    four kinds alone, and its devices stay one line each (E.63 #31).

    Args:
        tmp_path: Directory for the database.
        schema: The widget schema that wrote the row.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    store = migrated_store(db)
    noc = dashboard()
    with sqlite_uow_factory(store)() as uow:
        uow.dashboards.add(noc)
        uow.commit()
    raw_write(db, "UPDATE dashboard SET widget_schema = ?, widgets = ?",
              (schema, json.dumps(stored_widgets(schema))))  # fmt: skip
    site, port = SiteId(UUID(SITE_ID)), InterfaceId(UUID(PORT_ID))
    wanted = InterfaceCriteria(site_id=site, carrier="Example ISP", interest=InterestClass.HIGH)
    with sqlite_uow_factory(store)() as uow:
        (read,) = uow.dashboards.list_all(limit=5)
    assert read == replace(noc, about=PageAbout.SET, widgets=(
        PinnedInterfaces("Uplinks", (port,), graphs=False),
        InterfaceSelection("WAN", wanted, 40),
        DeviceSelection("Core", DeviceCriteria(site_id=site), 25),
        RankingWidget("Busiest", RankingKind.ERRORS, InterfaceCriteria(wan_only=True), "6h", 5),
    ))  # fmt: skip
    assert {(w.width.value, w.height.value) for w in read.widgets} == {("full", "middle")}
    store.close()


def test_bak_t01_a_metadata_backup_restores_dashboards_intact(tmp_path: Path) -> None:
    """BAK-T01: a backup copy holds every dashboard with its UUID, widgets, and version.

    Args:
        tmp_path: Directory for the database and the backup.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    store = migrated_store(db)
    noc = dashboard()
    with sqlite_uow_factory(store)() as uow:
        uow.dashboards.add(noc)
        changed = uow.dashboards.update(replace(noc, description="v2"))
        uow.commit()
    copy = manager(db).backup(tmp_path / "backups", UTC)
    store.close()
    restored = SqliteMetadataStore(copy)
    with sqlite_uow_factory(restored)() as uow:
        assert uow.dashboards.get(noc.id) == changed
        assert uow.dashboards.list_all(limit=10) == (changed,)
    restored.close()


def test_dash007_widgets_from_a_newer_release_are_refused_not_guessed(tmp_path: Path) -> None:
    """DASH-007: a row whose widget schema is newer than this release reads as unusable.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    store = migrated_store(db)
    noc = dashboard()
    with sqlite_uow_factory(store)() as uow:
        uow.dashboards.add(noc)
        uow.commit()
    raw_write(db, "UPDATE dashboard SET widget_schema = 9")
    with sqlite_uow_factory(store)() as uow, pytest.raises(StorageError) as exc:
        uow.dashboards.get(noc.id)
    assert "newer than this release" in str(exc.value)
    raw_write(db, "UPDATE dashboard SET widget_schema = 1, widgets = ?", (json.dumps([{}]),))
    with sqlite_uow_factory(store)() as uow, pytest.raises(StorageError):
        uow.dashboards.get(noc.id)
    store.close()


def test_c4_a_page_that_cannot_be_read_hides_no_other_in_the_list(tmp_path: Path) -> None:
    """DASH-007, E.61 #21: the list names the page of a newer release and a damaged one, with why.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    store = migrated_store(db)
    newer, good, damaged = (dashboard(name=name) for name in ("A newer", "B good", "C damaged"))
    with sqlite_uow_factory(store)() as uow:
        for page in (newer, good, damaged):
            uow.dashboards.add(page)
        uow.commit()
    later = json.dumps({"about": "wall", "widgets": [], "tabs": 3})  # a shape not known here
    write = "UPDATE dashboard SET widget_schema = ?, widgets = ? WHERE name = ?"
    raw_write(db, write, (9, later, newer.name))
    raw_write(db, write, (4, "[{", damaged.name))
    with sqlite_uow_factory(store)() as uow:
        first, second, third = uow.dashboards.list_all(limit=5)
    assert second == good
    assert isinstance(first, UnreadableDashboard)
    assert (first.id, first.name, first.version, first.updated_by) == (
        newer.id, "A newer", 1, "alice")  # fmt: skip
    assert "schema 9, newer than this release's" in first.reason
    assert isinstance(third, UnreadableDashboard)
    assert third.reason == "a stored dashboard is not valid"
    store.close()


@pytest.mark.parametrize("kind", [SectionKind.COMBINED, SectionKind.GROUP_DELAY])
def test_dash007_an_older_release_names_a_page_with_a_new_kind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: SectionKind
) -> None:
    """DASH-007, E.61 #21: a release of schema 4 says "update vakr", and opens its own pages.

    Args:
        tmp_path: Directory for the database.
        monkeypatch: Makes this release one of schema 4.
        kind: The kind that such a release does not know.

    Returns:
        None

    Raises:
        None
    """
    db = tmp_path / METADATA_FILE
    store = migrated_store(db)
    section = next(s for s in every_section() if s.kind is kind)
    new, old = dashboard(name="A new", widgets=(section,)), dashboard(name="B old")
    with sqlite_uow_factory(store)() as uow:
        uow.dashboards.add(new)
        uow.dashboards.add(old)
        uow.commit()
    raw_write(db, "UPDATE dashboard SET widget_schema = 4 WHERE name = ?", (old.name,))
    monkeypatch.setattr(dashboards, "WIDGET_SCHEMA", 4)
    with sqlite_uow_factory(store)() as uow:
        first, second = uow.dashboards.list_all(limit=5)
        with pytest.raises(StorageError, match="update vakr"):
            uow.dashboards.get(new.id)
    assert isinstance(first, UnreadableDashboard)
    assert first.name == "A new"
    assert "schema 5, newer than this release's 4; update vakr" in first.reason
    assert second == old
    store.close()
