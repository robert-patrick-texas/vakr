"""A stack's ports in the hardware view, each named by an interface (ADR-038, E.46 #65, #66).

CISCO-STACKWISE-MIB keys its port table by ``ifIndex``, which is never
identity: the view names each port by the interface with that ``ifIndex`` in
vakr's last discovery, for display only, and shows "ifIndex N" without one
(DISC-008: the name and member are ``None`` with ``not_found``).

Dependencies:
    pytest; tests.unit.query.query_testkit, hardware_testkit.

Example:
    $ uv run pytest tests/unit/query/test_query_stack_ports.py
"""

import pytest

from tests.unit.query.hardware_testkit import store_hardware
from tests.unit.query.query_testkit import Fleet
from vakr.domain.hardware import PortState
from vakr.domain.set_values import MissingReason
from vakr.query.hardware import read_hardware
from vakr.query.hardware_ports import port_label

UP, DOWN = PortState.UP, PortState.DOWN
GONE = {"interface": MissingReason.NOT_FOUND, "member": MissingReason.NOT_FOUND}


def test_meta001_stack_ports_are_named_by_interface_and_listed_by_member() -> None:
    """META-001, invariant 6, E.46 #65: the name is display only; a port without one says ifIndex.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    device = fleet.device("stack1")
    store_hardware(fleet.uow, device.id, "stack3")
    fleet.interface(device, "StackPort2/2", if_index=66)
    fleet.interface(device, "StackPort1/1", if_index=63)
    fleet.interface(device, "StackSub-St3-1", if_index=67)  # as a Catalyst 9300 names it
    fleet.interface(device, "StackPort2", if_index=68)  # a name that gives no member
    fleet.interface(device, "Te1/1/1", if_index=101)  # no stack port
    view = read_hardware(fleet.uow, "stack1")
    assert view is not None
    assert [(p.if_index, p.interface, p.member, p.state) for p in view.stack_ports] == [
        (63, "StackPort1/1", 1, UP), (66, "StackPort2/2", 2, UP), (67, "StackSub-St3-1", 3, UP),
        (64, None, None, UP), (65, None, None, UP), (68, "StackPort2", None, UP)]  # fmt: skip
    assert view.stack_ports[0].reasons == {}
    assert view.stack_ports[3].reasons == GONE
    assert view.stack_ports[5].reasons == {"member": MissingReason.NOT_FOUND}
    assert [port_label(p) for p in view.stack_ports[2:4]] == ["StackSub-St3-1", "ifIndex 64"]


def test_disc008_ports_toward_a_gone_member_are_down() -> None:
    """DISC-008, E.46 #65: a port's state comes from the device; a member's ports stay listed.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    device = fleet.device("stack1")
    store_hardware(fleet.uow, device.id, "stack_missing")
    fleet.interface(device, "StackPort3/1", if_index=67)
    view = read_hardware(fleet.uow, "stack1")
    assert view is not None
    assert (view.stack_ports[0].interface, view.stack_ports[0].member) == ("StackPort3/1", 3)
    assert {p.if_index: p.state for p in view.stack_ports}[67] is DOWN
    assert {p.if_index: p.state for p in view.stack_ports}[63] is UP


def test_e46_no_stack_port_reads_no_interface(monkeypatch: pytest.MonkeyPatch) -> None:
    """E.46 #66: a device with no stack ports costs no read of its interfaces.

    Args:
        monkeypatch: Makes a read of the interfaces fail the test.

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    device = fleet.device("r1")
    store_hardware(fleet.uow, device.id, "router")
    fleet.interface(device, "Gi0/0/0", if_index=1)

    def no_read(*_: object) -> None:
        """Fail: no interface is to be read.

        Args:
            *_: Ignored.

        Returns:
            None

        Raises:
            AssertionError: Always.
        """
        raise AssertionError("read the interfaces of a device with no stack ports")

    monkeypatch.setattr("vakr.query.hardware_ports.pages", no_read)
    view = read_hardware(fleet.uow, "r1")
    assert view is not None
    assert view.stack_ports == ()
