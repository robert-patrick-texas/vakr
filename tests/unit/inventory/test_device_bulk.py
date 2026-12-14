"""Bulk device moves and retirements through the service, all or nothing (META-006, META-009, E.37).

``DeviceBulkEditor`` over a memory store: up to 500 distinct devices per
change, each checked as its own edit would be; a device ``inventory.toml``
manages, a missing or retired site, or any device's problem refuses the
whole change and writes nothing; every device that changes is audited on
its own. Addresses are RFC 5737 documentation addresses.

Dependencies:
    pytest; vakr.inventory.edits; tests.unit.query.query_testkit.

Example:
    $ uv run pytest tests/unit/inventory/test_device_bulk.py
"""

import pytest

from tests.contract import contract_samples as samples
from tests.unit.query.query_testkit import Fleet
from vakr.domain.enums import AdminState
from vakr.domain.errors import NotFoundError, ValidationError
from vakr.domain.ids import DeviceId, new_id
from vakr.domain.paging import PageRequest
from vakr.inventory.edits.device_bulk import MAX_BULK_DEVICES, DeviceBulkEditor
from vakr.inventory.edits.ownership import FileManagedError
from vakr.inventory.errors import InventoryError
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.validate import Checks

CHECKS = Checks(frozenset({"network-v2c"}))
"""One credential name; no secret is involved (SEC-001)."""


def events(fleet: Fleet) -> list[tuple[str, str]]:
    """List the action and summary of every audit event, oldest first.

    Args:
        fleet: The stores.

    Returns:
        list[tuple[str, str]]: Action and summary.

    Raises:
        None
    """
    with fleet.uow() as uow:
        found = uow.audit.list_page(PageRequest(100)).items
    return [(e.action, e.summary) for e in reversed(found)]


def sites_of(fleet: Fleet, *devices: DeviceId) -> list[str | None]:
    """Name each device's site.

    Args:
        fleet: The stores.
        *devices: The devices.

    Returns:
        list[str | None]: Site names, in order.

    Raises:
        None
    """
    with fleet.uow() as uow:
        stored = [uow.devices.get(d) for d in devices]
        found = [uow.sites.get(d.site_id) if d and d.site_id else None for d in stored]
    return [s.name if s else None for s in found]


def state_of(fleet: Fleet, device: DeviceId) -> AdminState | None:
    """Read a device's admin state.

    Args:
        fleet: The stores.
        device: The device.

    Returns:
        AdminState | None: Its state, or ``None`` when it does not exist.

    Raises:
        None
    """
    with fleet.uow() as uow:
        found = uow.devices.get(device)
    return found.admin_state if found else None


def test_e37_a_bulk_move_gives_many_devices_one_site() -> None:
    """META-006, E.37, SEC-018: retired devices too; one audit event per moved device.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    dal, aus = fleet.site("dal1", "DAL1"), fleet.site("aus1", "AUS1")
    a = fleet.device("a", poll_address="192.0.2.1", site_id=dal.id, credential_ref="network-v2c")
    b = fleet.device("b", poll_address="192.0.2.2", credential_ref="network-v2c")
    c = fleet.device(
        "c", poll_address="192.0.2.3", site_id=aus.id, own_admin_state=AdminState.RETIRED
    )
    bulk = DeviceBulkEditor(fleet.uow, fleet.clock, lambda: CHECKS)
    done = bulk.move([a.id, b.id, c.id], "aus1", actor="alice", request_id="r1")
    assert (done.changed, done.unchanged) == ((a.id, b.id), (c.id,))
    assert sites_of(fleet, a.id, b.id, c.id) == ["aus1", "aus1", "aus1"]
    assert events(fleet) == [("device.update", "a: site: dal1 -> aus1"),
                             ("device.update", "b: site: none -> aus1")]  # fmt: skip
    out = bulk.move([a.id, c.id], None, actor="alice")
    assert (out.changed, sites_of(fleet, a.id, c.id)) == ((a.id, c.id), [None, None])
    assert state_of(fleet, c.id) is AdminState.RETIRED  # only the site changed


def test_e37_a_bulk_move_is_all_or_nothing() -> None:
    """E.37, CONF-008, META-008: bounds, the site, the file, and each device's checks.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.site("dal1", "DAL1")
    fleet.add("sites", samples.site("old", code="OLD", retired=True))
    ok = fleet.device("ok", poll_address="192.0.2.1", credential_ref="network-v2c")
    lost = fleet.device("lost", poll_address="192.0.2.2", credential_ref="gone")
    filed = fleet.device("filed", poll_address="192.0.2.3", managed_by=FILE_OWNER)
    bulk = DeviceBulkEditor(fleet.uow, fleet.clock, lambda: CHECKS)
    with pytest.raises(ValidationError, match="1 to 500"):
        bulk.move([], "dal1", actor="alice")
    with pytest.raises(ValidationError, match="1 to 500"):
        bulk.move([DeviceId(new_id(DeviceId)) for _ in range(MAX_BULK_DEVICES + 1)], None,
                  actor="alice")  # fmt: skip
    with pytest.raises(ValidationError, match="named twice"):
        bulk.move([ok.id, ok.id], "dal1", actor="alice")
    with pytest.raises(NotFoundError):
        bulk.move([ok.id, DeviceId(new_id(DeviceId))], "dal1", actor="alice")
    with pytest.raises(FileManagedError) as owned:
        bulk.move([ok.id, filed.id], "dal1", actor="alice")
    assert (owned.value.fields, "inventory.toml" in str(owned.value)) == (("devices[1]",), True)
    for site, why in (("nowhere", "no site 'nowhere'"), ("old", "site 'old' is retired")):
        with pytest.raises(InventoryError, match=why) as caught:
            bulk.move([ok.id], site, actor="alice")
        assert [i.path for i in caught.value.issues] == ["site"]
    with pytest.raises(InventoryError) as caught:
        bulk.move([ok.id, lost.id], "dal1", actor="alice")
    assert [i.path for i in caught.value.issues] == ["devices[1].credential"]
    assert sites_of(fleet, ok.id, lost.id) == [None, None]
    assert events(fleet) == []


def test_meta009_a_bulk_retirement_retires_many() -> None:
    """META-009, E.37, SEC-018: soft deletes; retired ones are unchanged; the file refuses all.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    a = fleet.device("a", poll_address="192.0.2.1")
    b = fleet.device("b", poll_address="192.0.2.2", own_admin_state=AdminState.RETIRED)
    filed = fleet.device("filed", poll_address="192.0.2.3", managed_by=FILE_OWNER)
    bulk = DeviceBulkEditor(fleet.uow, fleet.clock, lambda: CHECKS)
    with pytest.raises(FileManagedError):
        bulk.retire([a.id, filed.id], actor="alice")
    done = bulk.retire([a.id, b.id], actor="alice", request_id="r2")
    assert (done.changed, done.unchanged) == ((a.id,), (b.id,))
    assert state_of(fleet, a.id) is AdminState.RETIRED
    assert events(fleet) == [("device.retire", "a: admin_state: enabled -> retired")]


def test_e37_a_device_that_no_longer_parses_refuses_the_move() -> None:
    """E.37 #15, META-010: a stored record the file's rules now refuse is named by position.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.site("dal1", "DAL1")
    ok = fleet.device("ok", poll_address="192.0.2.1", credential_ref="network-v2c")
    fast = fleet.device("fast", poll_address="192.0.2.2", credential_ref="network-v2c",
                        poll_interval_s=5)  # below the 30 s the file allows (E.18)  # fmt: skip
    bulk = DeviceBulkEditor(fleet.uow, fleet.clock, lambda: CHECKS)
    with pytest.raises(InventoryError) as caught:
        bulk.move([ok.id, fast.id], "dal1", actor="alice")
    assert [i.path for i in caught.value.issues] == ["devices[1].interval"]
    assert sites_of(fleet, ok.id, fast.id) == [None, None]
    assert events(fleet) == []
