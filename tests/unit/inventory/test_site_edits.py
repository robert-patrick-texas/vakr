"""Site management through the service: add, change, remove, restore (META-006, META-009, E.37).

``SiteEditor`` over a memory store, and once over SQLite: a new site is
API-managed and audited, the ``[[sites]]`` field rules apply, a stale
version is a conflict, a site ``inventory.toml`` manages is refused naming
the file, and removal is the soft delete. Removal is refused while any
device, retired ones included, names the site (the owner's decision of
2026-11-26), and no device, file, or import may name a retired site.

Dependencies:
    pytest; vakr.inventory.edits; tests.unit.query.query_testkit.

Example:
    $ uv run pytest tests/unit/inventory/test_site_edits.py
"""

from dataclasses import replace
from pathlib import Path

import pytest

from tests.contract import contract_samples as samples
from tests.unit.adapters.sqlite.sqlite_testkit import factory, migrated_store
from tests.unit.inventory.bulk_fixtures import plan_of
from tests.unit.query.query_testkit import Fleet
from vakr.domain.enums import AdminState
from vakr.domain.errors import ConflictError, NotFoundError
from vakr.domain.ids import CollectorId, SiteId, new_id
from vakr.domain.inventory import API_MANAGED
from vakr.domain.paging import PageRequest
from vakr.domain.region_tree import RegionRef
from vakr.inventory.edits.device_bulk import DeviceBulkEditor
from vakr.inventory.edits.device_fields import device_table, parse_device
from vakr.inventory.edits.device_writes import Author, store_change
from vakr.inventory.edits.devices import DeviceEditor
from vakr.inventory.edits.ownership import FileManagedError
from vakr.inventory.edits.records import stored_device
from vakr.inventory.edits.site_writes import SiteInUseError
from vakr.inventory.edits.sites import SiteEditor
from vakr.inventory.errors import InventoryError
from vakr.inventory.export_data import load_export
from vakr.inventory.model import FILE_OWNER, DeviceEntry, InventoryFile
from vakr.inventory.places import load_site_names
from vakr.inventory.service import InventoryService
from vakr.inventory.snapshot import load_snapshot
from vakr.inventory.validate import Checks, validate
from vakr.policy.rules import Policy

CHECKS = Checks(frozenset({"network-v2c"}))
"""One credential name; no secret is involved (SEC-001)."""


def audit_actions(fleet: Fleet) -> list[tuple[str, str]]:
    """List the actor and action of every audit event, oldest first.

    Args:
        fleet: The stores.

    Returns:
        list[tuple[str, str]]: Actor and action.

    Raises:
        None
    """
    with fleet.uow() as uow:
        events = uow.audit.list_page(PageRequest(100)).items
    return [(e.actor, e.action) for e in reversed(events)]


def test_meta006_an_admin_adds_and_changes_a_site() -> None:
    """META-006, SEC-018, DB-003: API-managed, the file's rules, audited, merged, versioned.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    sites = SiteEditor(fleet.uow, fleet.clock)
    service = InventoryService(fleet.uow, new_id(CollectorId), Policy(), fleet.clock)
    south = fleet.add("regions", samples.region("US-South"))
    before = service.change_counter()
    made = sites.create({"name": "dal1", "code": "DAL1", "region": "us-south",
                         "time_zone": "America/Chicago", "description": "Dallas primary"},
                        actor="alice")  # fmt: skip
    s = made.site
    assert (s.region_id, made.region) == (south.id, RegionRef(south.id, "US-South", "US-South"))
    assert (s.managed_by, s.code, s.version, s.retired, made.devices) == (
        API_MANAGED, "DAL1", 1, False, 0)  # fmt: skip
    assert made.changes == (
        "created",
        "code: none -> DAL1",
        "region: none -> US-South",
        "time_zone: none -> America/Chicago",
        "description changed",
    )
    assert service.change_counter() > before
    changed = sites.update(s.id, {"region": None, "code": "DFW1", "name": "dfw1"}, version=1,
                           actor="bob")  # fmt: skip
    assert (changed.site.name, changed.site.code, changed.region) == ("dfw1", "DFW1", None)
    assert changed.changes == (
        "name: dal1 -> dfw1",
        "code: DAL1 -> DFW1",
        "region: US-South -> none",
    )
    assert sites.update(s.id, {"code": "DFW1"}, version=2, actor="bob").changes == ()
    with pytest.raises(ConflictError):
        sites.update(s.id, {"description": "x"}, version=1, actor="bob")
    with pytest.raises(NotFoundError):
        sites.update(SiteId(new_id(SiteId)), {"code": "X"}, version=1, actor="bob")
    assert audit_actions(fleet) == [("alice", "site.create"), ("bob", "site.update")]


def test_meta006_site_fields_follow_the_file_rules() -> None:
    """META-006, META-010, CONF-008: name rule, IANA zone, unknown keys, a taken name.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.site("dal1", "DAL1")
    sites = SiteEditor(fleet.uow, fleet.clock)
    with pytest.raises(InventoryError) as caught:
        sites.create({"name": "dal1", "time_zone": "Mars/Olympus"}, actor="alice")
    assert [i.path for i in caught.value.issues] == ["time_zone"]  # field rules first
    with pytest.raises(InventoryError) as caught:
        sites.create({"name": "dal1"}, actor="alice")
    assert caught.value.issues[0].path == "name"
    assert "already the name of site" in caught.value.issues[0].reason
    with pytest.raises(InventoryError) as caught:
        sites.create({"name": "x", "uuid": "nope", "retired": True}, actor="alice")
    assert sorted(i.path for i in caught.value.issues) == ["retired", "uuid"]
    with pytest.raises(InventoryError):
        sites.create({"name": "two\nlines"}, actor="alice")
    assert audit_actions(fleet) == []


def test_meta008_a_file_managed_site_is_read_only() -> None:
    """META-008, E.37: changes and removal are refused naming the file and each field.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    filed = fleet.add("sites", samples.site("fra1", code="FRA1", managed_by=FILE_OWNER))
    sites = SiteEditor(fleet.uow, fleet.clock)
    with pytest.raises(FileManagedError) as caught:
        sites.update(filed.id, {"region": "EU", "description": "x"}, version=1, actor="alice")
    assert caught.value.fields == ("region", "description")
    assert "managed by inventory.toml" in str(caught.value)
    with pytest.raises(FileManagedError) as caught:
        sites.retire(filed.id, version=None, actor="alice")
    assert caught.value.fields == ("retired",)
    assert sites.update(filed.id, {"code": "FRA1"}, version=1, actor="alice").changes == ()


def test_e37_a_site_with_devices_is_not_removed() -> None:
    """E.37, META-009: refused while any device names it, retired ones included; then retired.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    site = fleet.site("dal1", "DAL1")
    old = fleet.device("old-rtr", site_id=site.id, own_admin_state=AdminState.RETIRED)
    sites = SiteEditor(fleet.uow, fleet.clock)
    read = sites.get(site.id)
    assert read is not None
    assert read.devices == 1
    with pytest.raises(SiteInUseError, match="1 device") as caught:
        sites.retire(site.id, version=1, actor="alice")
    assert caught.value.devices == 1
    with fleet.uow() as uow:  # nothing was written
        assert uow.sites.get(site.id) == site
    DeviceEditor(fleet.uow, fleet.clock, lambda: CHECKS).update(
        old.id, {"site": None}, version=1, actor="alice")  # fmt: skip
    gone = sites.retire(site.id, version=1, actor="alice")
    assert (gone.site.retired, gone.site.version, gone.changes) == (
        True, 2, ("retired: False -> True",))  # fmt: skip
    assert sites.retire(site.id, version=None, actor="alice").changes == ()
    assert audit_actions(fleet)[-1] == ("alice", "site.retire")


def test_e37_no_device_may_name_a_retired_site_until_it_is_restored() -> None:
    """E.37: device edits, inventory.toml, and new sites refuse it; ``retired: false`` restores.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    site = fleet.add("sites", samples.site("dal1", code="DAL1", retired=True))
    devices = DeviceEditor(fleet.uow, fleet.clock, lambda: CHECKS)
    with pytest.raises(InventoryError, match="is retired") as caught:
        devices.create({"name": "edge9", "address": "192.0.2.9", "site": "dal1"}, actor="alice")
    assert [i.path for i in caught.value.issues] == ["site"]
    entry = DeviceEntry("devices[0]", "edge9", "192.0.2.9", site="dal1")
    inv = InventoryFile("inventory.toml", devices=(entry,))
    with fleet.uow() as uow:
        found = validate(inv, load_snapshot(uow, inv), CHECKS)
        listed = load_export(uow, "all")
    assert [(i.path, i.reason) for i in found.problems] == [
        ("devices[0].site", "site 'dal1' is retired")]  # fmt: skip
    assert listed.sites == ()
    with pytest.raises(InventoryError) as refused:  # E.38: an import follows the same rule
        plan_of(fleet.uow, b"name,address,site\nedge9,192.0.2.9,dal1\n", "devices.csv")
    assert "site 'dal1' is retired" in refused.value.lines[0]
    sites = SiteEditor(fleet.uow, fleet.clock)
    with pytest.raises(InventoryError, match="restore it instead"):
        sites.create({"name": "dal1"}, actor="alice")
    back = sites.update(site.id, {"retired": None}, version=1, actor="alice")
    assert (back.site.retired, back.changes) == (False, ("retired: True -> False",))
    made = devices.create({"name": "edge9", "address": "192.0.2.9", "site": "dal1"}, actor="alice")
    assert made.stored.site == "dal1"


def test_e37_a_device_write_refuses_a_site_retired_meanwhile() -> None:
    """E.37: the site is read again after the write, so a retired site never holds a device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    site = fleet.site("dal1", "DAL1")
    device = fleet.device("edge1", poll_address="192.0.2.10")
    with fleet.uow() as uow:
        sites = load_site_names(uow)
        stored = stored_device(uow, device, sites)
        entry = parse_device(device_table(stored) | {"site": "dal1"})
        uow.sites.update(replace(site, retired=True), writer=API_MANAGED)  # another admin
        with pytest.raises(InventoryError, match="retired while this change was made"):
            store_change(uow, stored, entry, ("site: none -> dal1",),
                         Author("alice", None, fleet.clock.now_utc()), sites=sites,
                         version=None)  # fmt: skip


def test_e37_a_rename_warns_when_the_file_names_the_site(tmp_path: Path) -> None:
    """E.37: on SQLite, a renamed site warns about file-managed devices; a refusal rolls back.

    Args:
        tmp_path: Directory for the database.

    Returns:
        None

    Raises:
        None
    """
    store = migrated_store(tmp_path / "metadata.db")
    uow = factory(store)
    fleet = Fleet()
    sites = SiteEditor(uow, fleet.clock)
    made = sites.create({"name": "dal1"}, actor="alice")
    with uow() as w:
        w.devices.add(samples.device("edge1", site_id=made.site.id, managed_by=FILE_OWNER,
                                     tags=frozenset(), groups=frozenset()))  # fmt: skip
        w.commit()
    renamed = sites.update(made.site.id, {"name": "dal-1"}, version=1, actor="alice")
    assert [w.path for w in renamed.warnings] == ["name"]
    assert "inventory.toml" in renamed.warnings[0].reason
    with pytest.raises(SiteInUseError):
        sites.retire(made.site.id, version=2, actor="alice")
    after = sites.get(made.site.id)
    assert after is not None
    assert after.site == renamed.site  # the refused write was rolled back
    store.close()


def test_sec018_a_site_description_is_never_echoed() -> None:
    """SEC-018, E.37: the audit says the description changed, never what it says.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    sites = SiteEditor(fleet.uow, fleet.clock)
    made = sites.create({"name": "dal1", "description": "first words"}, actor="alice")
    changed = sites.update(made.site.id, {"description": "other words"}, version=1, actor="bob")
    assert changed.changes == ("description changed",)
    with fleet.uow() as uow:
        found = uow.audit.list_page(PageRequest(10)).items
    assert sorted(e.action for e in found) == ["site.create", "site.update"]
    assert all("description changed" in e.summary for e in found)
    assert [e.summary for e in found if "words" in e.summary] == []


def test_e37_a_disabled_file_device_holds_its_site() -> None:
    """E.37 #19 (gap): a file device dropped from the file is disabled but stays the file's.

    It keeps its site, so the site is not retired, and only the file can move
    it: put it back in the file with another site, or none, and apply.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    sites = SiteEditor(fleet.uow, fleet.clock)
    made = sites.create({"name": "dal1"}, actor="alice")
    left = fleet.device("left", poll_address="192.0.2.50", site_id=made.site.id,
                        managed_by=FILE_OWNER, own_admin_state=AdminState.DISABLED)  # fmt: skip
    with pytest.raises(SiteInUseError, match=r"in inventory\.toml for a device it manages$"):
        sites.retire(made.site.id, version=None, actor="alice")
    with pytest.raises(FileManagedError):
        DeviceBulkEditor(fleet.uow, fleet.clock, lambda: CHECKS).move([left.id], None,
                                                                      actor="alice")  # fmt: skip
