"""The identity a device reports, the member an interface is on, and all derivations at once.

The vendor, PID and serial number come from a single device's chassis, or
from a stack's active member's chassis: never from a guess at one of a
stack's chassis (ADR-038). On Cisco, an interface whose first number is a
member's switch number belongs to that member. ``device_hardware`` is the
one call that every reader makes.

Dependencies:
    re: Interface names.
    vakr.domain.observed: The single derivations.

Safety:
    Pure.

Example:
    >>> enterprise_number("1.3.6.1.4.1.9.1.2494"), enterprise_number("1.3.6.1.2.1.1")
    (9, None)
    >>> member_number("TenGigabitEthernet2/1/4"), member_number("Vlan20")
    (2, None)
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from vakr.domain.enums import DeviceForm
from vakr.domain.hardware import EntityClass, PortState, StackMember, SystemGroup
from vakr.domain.object_sets import ENTITY_SET, STACKWISE_SET, SYSTEM_SET
from vakr.domain.observed import (
    ObservedHardware,
    active_member,
    hardware,
    number,
    observed_form,
    stack_members,
    stack_ports,
    system_group,
)
from vakr.domain.set_values import MissingReason, StoredSet

HARDWARE_SETS = (SYSTEM_SET, ENTITY_SET, STACKWISE_SET)
"""The sets ``device_hardware`` derives from: what a reader asks the store for."""
_ENTERPRISES = "1.3.6.1.4.1."
_MEMBER_NUMBER = re.compile(r"StackSub-St(\d+)-\d|[A-Za-z-]+?(\d+)/")
"""A Cisco port's switch: ``StackSub-St2-1``, a stack port, or ``Te2/1/4`` (E.46 #12, E.74)."""


@dataclass(frozen=True, slots=True)
class ObservedIdentity:
    """What the device says it is: from its chassis, or a stack's active member.

    Attributes:
        vendor: ``entPhysicalMfgName``.
        pid: ``entPhysicalModelName``.
        serial_number: ``entPhysicalSerialNum``.
        enterprise_number: The arc after ``1.3.6.1.4.1.`` in ``sysObjectID``.
        reasons: For each field that is ``None``, why.
    """

    vendor: str | None = None
    pid: str | None = None
    serial_number: str | None = None
    enterprise_number: int | None = None
    reasons: Mapping[str, MissingReason] = field(default_factory=dict)


def enterprise_number(sys_object_id: str | None) -> int | None:
    """Return the enterprise number in a ``sysObjectID``: the arc after ``1.3.6.1.4.1.``.

    Args:
        sys_object_id: Dotted decimal, or ``None``.

    Returns:
        int | None: The number, such as 9 for Cisco; ``None`` outside ``enterprises``.

    Raises:
        None
    """
    if not sys_object_id or not sys_object_id.startswith(_ENTERPRISES):
        return None
    return number(sys_object_id[len(_ENTERPRISES) :].split(".")[0])


def identity(found: ObservedHardware, members: Sequence[StackMember],
             system: SystemGroup) -> ObservedIdentity:  # fmt: skip
    """Return the vendor, PID and serial number the device reports.

    A single device's come from its one chassis; a stack's from its active
    member's chassis. With no chassis, two and no active member, or a blank
    value, the field is ``None`` with its reason.

    Args:
        found: The ENTITY-MIB entries.
        members: The stack's members, if any.
        system: The system group, for the enterprise number.

    Returns:
        ObservedIdentity: The values and the reasons for those missing.

    Raises:
        None
    """
    chassis = [e for e in found.entries if e.entity_class is EntityClass.CHASSIS]
    active = active_member(members)
    if active is not None:
        chassis = [e for e in chassis if e.index == active.entity_index]
    source = chassis[0] if len(chassis) == 1 else None
    values: dict[str, str | None] = {"vendor": None, "pid": None, "serial_number": None}
    if source is not None:
        values = {"vendor": source.mfg_name, "pid": source.model_name,
                  "serial_number": source.serial_number}  # fmt: skip
    gone = MissingReason.BLANK if source else (found.reason or MissingReason.NOT_FOUND)
    reasons = {name: gone for name, value in values.items() if value is None}
    enterprise = enterprise_number(system.object_id)
    if enterprise is None:
        reasons["enterprise_number"] = system.reasons.get("object_id", MissingReason.NOT_FOUND)
    return ObservedIdentity(values["vendor"], values["pid"], values["serial_number"], enterprise,
                            reasons)  # fmt: skip


def member_number(if_name: str | None) -> int | None:
    """Return the member number that a Cisco interface name gives.

    It is the first number, before a slash, or the number after "St" in the name
    of a Catalyst 9300's stack port.

    Args:
        if_name: ``ifName``, such as ``GigabitEthernet3/0/12`` or ``StackSub-St3-1``.

    Returns:
        int | None: The number; ``None`` for another name, such as ``Vlan20``.

    Raises:
        None
    """
    found = _MEMBER_NUMBER.match(if_name or "")
    return int(found.group(1) or found.group(2)) if found else None


def member_of(if_name: str | None, members: Sequence[StackMember]) -> StackMember | None:
    """Return the stack member a Cisco interface belongs to (ADR-038 decision 3).

    Args:
        if_name: ``ifName``.
        members: The stack's members.

    Returns:
        StackMember | None: The member whose switch number starts the name, else ``None``
        (such as ``GigabitEthernet0/0``, the management port).

    Raises:
        None
    """
    wanted = member_number(if_name)
    return next((m for m in members if m.switch_number == wanted), None)


@dataclass(frozen=True, slots=True)
class DeviceHardware:
    """Everything derived from one device's stored sets: what every reader reads.

    Attributes:
        system: The system group.
        hardware: The chassis and stack entries, or why there are none.
        form: The observed form.
        members: A stack's members by switch number.
        identity: The observed vendor, PID and serial number.
        stack_ports: Each stack port's state by ``ifIndex``.
    """

    system: SystemGroup
    hardware: ObservedHardware
    form: DeviceForm | None
    members: tuple[StackMember, ...]
    identity: ObservedIdentity
    stack_ports: tuple[tuple[int, PortState | None], ...]


def device_hardware(sets: Mapping[str, StoredSet]) -> DeviceHardware:
    """Derive everything from one device's stored sets.

    Args:
        sets: The device's stored sets by name; a set never read is absent.

    Returns:
        DeviceHardware: The derived records.

    Raises:
        None
    """
    system = system_group(sets.get(SYSTEM_SET))
    found = hardware(sets.get(ENTITY_SET))
    members = stack_members(found, sets.get(STACKWISE_SET))
    ports = stack_ports(sets.get(STACKWISE_SET))
    return DeviceHardware(system, found, observed_form(found), members,
                          identity(found, members, system), ports)  # fmt: skip
