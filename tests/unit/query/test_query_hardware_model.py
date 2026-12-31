"""The model that vakr recognizes, on the device's hardware view (ADR-038 phase 1b, E.47).

Requirement IDs: META-001, META-016, DISC-008; E.47 #3 and #4.

Dependencies:
    tests.unit.query.query_testkit, hardware_testkit; the contract's example catalog.

Example:
    $ uv run pytest tests/unit/query/test_query_hardware_model.py
"""

from dataclasses import replace
from uuid import UUID

from tests.simulators.snmp.hardware_dataset import PID, ROUTER_PID, STACK_SERIALS
from tests.unit.inventory.source_bundles import CATALOG
from tests.unit.query.hardware_testkit import declared_stack, store_hardware
from tests.unit.query.query_testkit import Fleet
from vakr.cli.cmd_device_hardware import hardware_lines
from vakr.domain.enums import DeviceForm
from vakr.domain.model_catalog import MatchedBy
from vakr.domain.set_values import MissingReason
from vakr.domain.source import HIRDIR, FromSource
from vakr.inventory.source.bundle import read_bundle
from vakr.query.hardware import read_hardware
from vakr.query.hardware_views import HardwareDifference

C9300_24P = UUID("0193a8e2-6c1f-7a10-8b2c-3d4e5f000042")
"""The example catalog's C9300-24P: another model than the one the stack reports."""


def _fleet() -> Fleet:
    """Return a fleet whose node holds the contract's example catalog.

    Args:
        None

    Returns:
        Fleet: The fleet.

    Raises:
        None
    """
    fleet, found = Fleet(), read_bundle(CATALOG.read_bytes()).catalog
    assert found is not None
    with fleet.uow() as uow:
        uow.model_catalog.replace(found)
        uow.commit()
    return fleet


def _stack(fleet: Fleet, name: str, **declared: object) -> str:
    """Add a stack of three from hirdir.

    Args:
        fleet: The fleet.
        name: Its name.
        **declared: Fields of the declared hardware to change.

    Returns:
        str: Its name.

    Raises:
        None
    """
    said = replace(declared_stack(STACK_SERIALS, PID), **declared)
    said_all = FromSource(name, form=DeviceForm.STACK, hardware=said)
    device = fleet.device(name, managed_by=HIRDIR, from_source=said_all)
    store_hardware(fleet.uow, device.id, "stack3")
    return device.name


def test_e47_the_model_is_recognized_by_its_pid() -> None:
    """E.47 #3: a router's PID finds its model; no difference without hirdir's entry.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = _fleet()
    store_hardware(fleet.uow, fleet.device("rtr1").id, "router")
    view = read_hardware(fleet.uow, "rtr1")
    assert view is not None
    m = view.model
    assert (m.pid, m.model_name, m.vendor, m.matched_by) == (
        ROUTER_PID, "Catalyst 8300", "Cisco", MatchedBy.PID)  # fmt: skip
    assert m.catalog_entry_hid is not None
    assert (m.reasons, view.differences) == ({}, ())


def test_e47_another_model_than_hirdirs_is_a_difference() -> None:
    """E.47 #4: the stack reports a C9300-48P where hirdir names the C9300-24P's entry.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = _fleet()
    other = _stack(fleet, "st1", catalog_entry_hid=C9300_24P, model_name="Catalyst 9300", pid=None)
    view = read_hardware(fleet.uow, other)
    assert view is not None
    assert view.model.pid == PID
    assert HardwareDifference("model", None, "Catalyst 9300",
                              "Catalyst 9300 (C9300-48P)") in view.differences  # fmt: skip
    same = read_hardware(
        fleet.uow, _stack(fleet, "st2", catalog_entry_hid=view.model.catalog_entry_hid)
    )
    assert same is not None
    assert [d.field for d in same.differences if d.field == "model"] == []


def test_e47_the_vendor_is_compared_with_the_catalogs_names() -> None:
    """E.47 #4, E.46 #49: hirdir's vendor is compared with the catalog vendor's name and aliases.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = _fleet()
    alias = read_hardware(fleet.uow, _stack(fleet, "st1", vendor="cisco systems"))
    assert alias is not None
    assert [d for d in alias.differences if d.field == "vendor"] == []
    other = read_hardware(fleet.uow, _stack(fleet, "st2", vendor="Example Networks"))
    assert other is not None
    assert HardwareDifference("vendor", None, "Example Networks", "Cisco") in other.differences
    assert other.identity.vendor is None  # the stack leaves entPhysicalMfgName blank
    note = "from the SNMP ID, confirmed by the chassis"
    assert f"Vendor: Cisco (hirdir: Example Networks), {note}" in hardware_lines(other)


def test_e47_two_spellings_of_one_model_are_no_pid_difference() -> None:
    """E.47 #4: hirdir's PID is an alias of the model that the stack reports by its PID.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = _fleet()
    alias = read_hardware(fleet.uow, _stack(fleet, "st1", pid="C9300-48P-A"))
    assert alias is not None
    assert [d for d in alias.differences if d.field == "pid"] == []
    other = read_hardware(fleet.uow, _stack(fleet, "st2", pid="C9300-24P"))
    assert other is not None
    assert HardwareDifference("pid", None, "C9300-24P", PID) in other.differences


def test_e47_no_catalog_is_no_model_with_a_reason() -> None:
    """E.47 #3, DISC-008: without a catalog the model is null, with the reason not_found.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    store_hardware(fleet.uow, fleet.device("rtr1").id, "router")
    view = read_hardware(fleet.uow, "rtr1")
    assert view is not None
    assert view.model.catalog_entry_hid is None
    assert view.model.reasons["catalog_entry_hid"] is MissingReason.NOT_FOUND
