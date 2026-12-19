"""A stack's ports for the hardware view, each named by an interface (ADR-038, E.46 #65, #66).

CISCO-STACKWISE-MIB keys its stack-port table by ``ifIndex``, which is never
identity (blueprint 4.3, invariant 6). The view names each port by the
interface that has that ``ifIndex`` in vakr's last discovery, for display
only, and takes the port's member from that name, by the rule of E.46 #12.
A port with no such interface is shown as "ifIndex N"; its name and member
are ``null`` with the reason ``not_found`` (DISC-008).

Dependencies:
    vakr.domain: The derivation and the reasons.
    vakr.ports.metadata: The device's interfaces.
    vakr.query: Paging, the read bounds and the interface's display name.

Safety:
    Read-only. One bounded read of a device's interfaces at the stack ports'
    ``ifIndex`` values (E.29 ``max_device_interfaces``), and only for a
    device with stack ports.

Example:
    >>> port_label(StackPortOut(63, None, None, None, {}))
    'ifIndex 63'
"""

from collections.abc import Collection, Mapping

from vakr.domain.ids import DeviceId
from vakr.domain.observed_identity import DeviceHardware, member_of
from vakr.domain.set_values import MissingReason
from vakr.ports.metadata import InterfaceFilter, MetadataUnitOfWork
from vakr.query.hardware_views import StackPortOut
from vakr.query.interface_rows import display_name
from vakr.query.settings import QueryLimits
from vakr.query.snapshot import pages

_MAX_INTERFACES = QueryLimits().max_device_interfaces
"""Interfaces one device view reads (E.29): a name past it is not found."""


def interface_names(uow: MetadataUnitOfWork, device_id: DeviceId,
                    wanted: Collection[int]) -> dict[int, str]:  # fmt: skip
    """Return the name of each interface that has a wanted ``ifIndex`` now.

    Args:
        uow: An open unit of work.
        device_id: The device.
        wanted: The stack ports' ``ifIndex`` values; none means no read.

    Returns:
        dict[int, str]: The display name by ``ifIndex``; the first interface wins.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    if not wanted:
        return {}
    where = InterfaceFilter(device_id=device_id, if_indexes=frozenset(wanted))
    interfaces, _ = pages(lambda p: uow.interfaces.list_page(p, where), _MAX_INTERFACES)
    names: dict[int, str] = {}
    for i in interfaces:
        if i.if_index is not None:
            names.setdefault(i.if_index, display_name(i))
    return names


def stack_port_rows(seen: DeviceHardware, names: Mapping[int, str]) -> tuple[StackPortOut, ...]:
    """Return a stack's ports, each with its interface's name and member, by member.

    Args:
        seen: The derived hardware.
        names: Interface names by ``ifIndex``, from ``interface_names``.

    Returns:
        tuple[StackPortOut, ...]: The ports by member, then ``ifIndex``; those
        with no member last.

    Raises:
        None
    """
    out = []
    for if_index, state in seen.stack_ports:
        name = names.get(if_index)
        found = member_of(name, seen.members)
        member = found.switch_number if found is not None else None
        values = {"interface": name, "member": member, "state": state}
        reasons = {k: MissingReason.NOT_FOUND for k, v in values.items() if v is None}
        out.append(StackPortOut(if_index, name, member, state, reasons))
    return tuple(sorted(out, key=lambda p: (p.member is None, p.member or 0, p.if_index)))


def port_label(port: StackPortOut) -> str:
    """Return how a front end names a port: its interface, else "ifIndex N".

    Args:
        port: The port.

    Returns:
        str: Such as ``StackPort1/1`` or ``ifIndex 63``.

    Raises:
        None
    """
    return port.interface if port.interface is not None else f"ifIndex {port.if_index}"
