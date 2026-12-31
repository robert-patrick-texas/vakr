"""A device's hardware on the read side: the view, the differences, the lists (ADR-038, E.46).

The view answers ``GET /api/v1/devices/{uuid}/hardware`` and ``vakr device
hardware``; the lists carry the observed vendor, PID and serial number, read
once per page (E.46 #44 to #53). A missing value is ``None`` with its reason
(DISC-008), never an empty string.

Dependencies:
    pytest; tests.unit.query.query_testkit, hardware_testkit.

Example:
    $ uv run pytest tests/unit/query/test_query_hardware.py
"""

from dataclasses import replace

import pytest

from tests.simulators.snmp.hardware_dataset import PID, ROUTER_PID, ROUTER_SERIAL, STACK_SERIALS
from tests.unit.query.hardware_testkit import count_reads, declared_stack, store_hardware
from tests.unit.query.query_testkit import Fleet
from vakr.domain.enums import DeviceForm
from vakr.domain.hardware import StackRole, SwitchState
from vakr.domain.set_values import MissingReason
from vakr.domain.source import HIRDIR, FromSource
from vakr.query import DeviceListRequest
from vakr.query.hardware import read_hardware
from vakr.query.hardware_views import HardwareDifference


def _stack(fleet: Fleet, shape: str = "stack3", **declared: object) -> str:
    """Add a stack from hirdir with a shape's hardware.

    Args:
        fleet: The fleet.
        shape: The hardware it reports.
        **declared: Fields of the declared hardware to change.

    Returns:
        str: Its name.

    Raises:
        None
    """
    said = replace(declared_stack(STACK_SERIALS, PID), **declared)
    said_all = FromSource("stack1", form=DeviceForm.STACK, hardware=said)
    device = fleet.device("stack1", managed_by=HIRDIR, from_source=said_all)
    store_hardware(fleet.uow, device.id, shape)
    return device.name


def test_meta001_a_stack_shows_its_members_identity_and_no_difference() -> None:
    """META-001, ADR-038 decisions 1 and 3: members are entries; identity is the master's.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    view = read_hardware(fleet.uow, _stack(fleet))
    assert view is not None
    assert (view.source, view.form, view.observed_form) == ("hirdir", DeviceForm.STACK,
                                                            DeviceForm.STACK)  # fmt: skip
    assert [e.entity_class for e in view.entries] == ["stack", "chassis", "chassis", "chassis"]
    assert [(m.switch_number, m.role, m.state, m.active, m.serial_number)
            for m in view.members] == [
        (1, StackRole.MASTER, SwitchState.READY, True, STACK_SERIALS[1]),
        (2, StackRole.STANDBY, SwitchState.READY, False, STACK_SERIALS[2]),
        (3, StackRole.MEMBER, SwitchState.READY, False, STACK_SERIALS[3])]  # fmt: skip
    assert (view.identity.pid, view.identity.serial_number) == (PID, STACK_SERIALS[1])
    assert view.identity.vendor is None
    assert view.identity.reasons == {"vendor": MissingReason.BLANK}
    assert view.members[0].reasons == {"vendor": MissingReason.BLANK}
    assert view.differences == ()
    assert view.declared.expected_members == 3
    assert [r.set_name for r in view.reads] == ["system", "entity-physical", "cisco-stackwise"]
    assert view.system.name == "stack-1.example.net"
    assert view.system.contact is None
    assert view.system.reasons["contact"] is MissingReason.NOT_FOUND


def test_disc008_a_missing_member_is_not_found_and_differs_in_count() -> None:
    """DISC-008, E.46: a gone member's serial is null with not_found; the count differs.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    view = read_hardware(fleet.uow, _stack(fleet, "stack_missing"))
    assert view is not None
    gone = view.members[2]
    assert (gone.role, gone.state, gone.serial_number, gone.model) == (
        StackRole.NOT_MEMBER, SwitchState.PROVISIONED, None, None)  # fmt: skip
    assert gone.reasons["serial_number"] is MissingReason.NOT_FOUND
    assert view.differences == (HardwareDifference("members", None, "3", "2"),)


def test_meta001_a_swapped_serial_and_pid_are_differences_without_case() -> None:
    """META-001, E.46: a swap shows on the device and on its member; case is no difference.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    serials = STACK_SERIALS | {2: "FOC0000Z999", 3: STACK_SERIALS[3].lower()}
    said = declared_stack(serials, PID)
    view = read_hardware(fleet.uow, _stack(fleet, serial_number="FOC0000Z111", pid="C9300-24P",
                                           members=said.members))  # fmt: skip
    assert view is not None
    assert view.differences == (
        HardwareDifference("pid", None, "C9300-24P", PID),
        HardwareDifference("serial_number", None, "FOC0000Z111", STACK_SERIALS[1]),
        HardwareDifference("serial_number", 2, "FOC0000Z999", STACK_SERIALS[2]))  # fmt: skip


def test_e46_a_stack_that_hirdir_records_as_single_differs_in_its_form() -> None:
    """E.46 #50: a stack that hirdir records as single shows both forms and the difference.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    device = fleet.device("sw1", managed_by=HIRDIR,
                          from_source=FromSource("sw1", form=DeviceForm.SINGLE))  # fmt: skip
    store_hardware(fleet.uow, device.id, "stack3")
    view = read_hardware(fleet.uow, "sw1")
    assert view is not None
    differs = (HardwareDifference("form", None, "single", "stack"),)
    assert (view.form, view.observed_form, view.differences) == (
        DeviceForm.SINGLE, DeviceForm.STACK, differs)  # fmt: skip


@pytest.mark.parametrize(("shape", "reason"), [("none", MissingReason.UNSUPPORTED),
                                               ("never", MissingReason.NOT_READ)])  # fmt: skip
def test_disc008_no_entity_mib_is_null_with_a_reason(shape: str, reason: MissingReason) -> None:
    """DISC-008, invariant 1: no ENTITY-MIB, or no read yet: null with why, never ''.

    Args:
        shape: The hardware shape, or ``never`` for no read at all.
        reason: The reason expected.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    device = fleet.device("r1")
    if shape != "never":
        store_hardware(fleet.uow, device.id, shape)
    view = read_hardware(fleet.uow, str(device.id))
    assert view is not None
    assert (view.entries, view.members, view.observed_form, view.source) == ((), (), None, None)
    assert view.reasons == {"entries": reason, "observed_form": reason}
    assert view.identity.serial_number is None
    assert view.identity.reasons["serial_number"] is reason
    assert view.declared.pid is None


def test_meta001_a_router_reports_its_chassis() -> None:
    """META-001: a router is single, with its chassis's PID, serial and maker.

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
    assert view.observed_form is DeviceForm.SINGLE
    assert (view.identity.vendor, view.identity.pid, view.identity.serial_number) == (
        "Cisco Systems Inc", ROUTER_PID, ROUTER_SERIAL)  # fmt: skip
    assert view.members == ()
    assert view.entries[0].reasons == {}
    assert read_hardware(fleet.uow, "nothing-by-this-name") is None


def test_e46_the_list_reads_the_hardware_once_a_page(monkeypatch: pytest.MonkeyPatch) -> None:
    """E.46, META-001: each row carries the observed values from one read of the page.

    Args:
        monkeypatch: Counts the reads of the store.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    _stack(fleet)
    store_hardware(fleet.uow, fleet.device("r1").id, "none")
    fleet.device("r2")
    calls = count_reads(monkeypatch)
    rows = {r.name: r for r in fleet.queries().device_list(DeviceListRequest()).rows}
    assert len(calls) == 1
    stack = rows["stack1"]
    assert stack.observed_pid is not None
    assert stack.observed_pid.value == PID
    assert stack.observed_serial_number is not None
    assert stack.observed_serial_number.text == STACK_SERIALS[1]
    assert stack.observed_vendor is not None
    assert (stack.observed_vendor.value, stack.observed_vendor.reason) == ("Cisco", None)  # E.76
    reasons = [getattr(rows[n].observed_pid, "reason", None) for n in ("r1", "r2")]
    assert reasons == ["not supported", "not read yet"]
    detail = fleet.queries().device_detail("stack1")
    assert detail is not None
    assert detail.row.observed_pid == stack.observed_pid
