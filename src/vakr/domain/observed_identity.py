"""The identity a device reports, the member an interface is on, and all derivations at once.

The vendor, PID and serial number come from a single device's chassis, or
from a stack's active member's chassis: never from a guess at one of a
stack's chassis (ADR-038). So does the enterprise number that confirms the
maker (``vakr.domain.maker``, E.76), and the software version where
``sysDescr`` has none. On Cisco, an interface whose first number is a
member's switch number belongs to that member. ``device_hardware`` is the
one call that every reader makes.

Dependencies:
    re: Interface names, and the version in ``sysDescr``.
    vakr.domain.observed: The single derivations.

Safety:
    Pure.

Example:
    >>> enterprise_number("1.3.6.1.4.1.9.1.2494"), enterprise_number("1.3.6.1.2.1.1")
    (9, None)
    >>> member_number("TenGigabitEthernet2/1/4"), member_number("Vlan20")
    (2, None)
    >>> software_version("Cisco IOS Software [IOSXE], Version 26.02.2, RELEASE SOFTWARE (fc3)")
    '26.02.2'
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from vakr.domain.enums import DeviceForm
from vakr.domain.hardware import (
    EntityClass,
    HardwareEntry,
    PortState,
    StackMember,
    SystemGroup,
)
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
_VERSION = re.compile(r"\bVersion\s+([^\s,]*\d[^\s,]*)")
"""The version in a ``sysDescr``: a word with a digit, up to a comma or a blank (E.76)."""


@dataclass(frozen=True, slots=True)
class ObservedIdentity:
    """What the device says it is: from its chassis, or a stack's active member.

    Attributes:
        vendor: ``entPhysicalMfgName``.
        pid: ``entPhysicalModelName``.
        serial_number: ``entPhysicalSerialNum``.
        enterprise_number: The arc after ``1.3.6.1.4.1.`` in ``sysObjectID``.
        chassis_number: The same arc in the chassis' ``entPhysicalVendorType``.
        software: The version in ``sysDescr``, else ``entPhysicalSoftwareRev`` (E.76).
        reasons: For each field that is ``None``, why.
    """

    vendor: str | None = None
    pid: str | None = None
    serial_number: str | None = None
    enterprise_number: int | None = None
    chassis_number: int | None = None
    software: str | None = None
    reasons: Mapping[str, MissingReason] = field(default_factory=dict)

    @property
    def number(self) -> int | None:
        """The enterprise number that names the maker: ``sysObjectID``'s, else the chassis' (E.76).

        Args:
            None

        Returns:
            int | None: The number; with ``two_makers`` it is one of the two.

        Raises:
            None
        """
        return self.chassis_number if self.enterprise_number is None else self.enterprise_number

    @property
    def two_makers(self) -> bool:
        """Whether the two enterprise numbers are both known and disagree (E.76).

        Args:
            None

        Returns:
            bool: True when they name two makers: vakr then names none.

        Raises:
            None
        """
        system, chassis = self.enterprise_number, self.chassis_number
        return system is not None and chassis is not None and system != chassis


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


def software_version(descr: str | None) -> str | None:
    """Return the version that a ``sysDescr`` gives: the word after "Version" (E.76).

    Args:
        descr: ``sysDescr``, or ``None``.

    Returns:
        str | None: Such as ``17.12.8`` or ``8.4(12)``; ``None`` where there is none.

    Raises:
        None
    """
    found = _VERSION.search(descr or "")
    return found.group(1) if found else None


def _source(found: ObservedHardware, members: Sequence[StackMember]) -> HardwareEntry | None:
    """Return the chassis that speaks for the device: its one, or the active member's.

    Args:
        found: The ENTITY-MIB entries.
        members: The stack's members, if any.

    Returns:
        HardwareEntry | None: The chassis; ``None`` with none, or with two and no active member.

    Raises:
        None
    """
    chassis = [e for e in found.entries if e.entity_class is EntityClass.CHASSIS]
    active = active_member(members)
    if active is not None:
        chassis = [e for e in chassis if e.index == active.entity_index]
    return chassis[0] if len(chassis) == 1 else None


def identity(found: ObservedHardware, members: Sequence[StackMember],
             system: SystemGroup) -> ObservedIdentity:  # fmt: skip
    """Return the vendor, PID, serial number and software version the device reports.

    A single device's come from its one chassis; a stack's from its active
    member's chassis. With no chassis, two and no active member, or a blank
    value, the field is ``None`` with its reason. The version comes from
    ``sysDescr`` first: many routers leave their chassis' blank (E.76).

    Args:
        found: The ENTITY-MIB entries.
        members: The stack's members, if any.
        system: The system group, for the enterprise number and the version.

    Returns:
        ObservedIdentity: The values and the reasons for those missing.

    Raises:
        None
    """
    source, version = _source(found, members), software_version(system.descr)
    values: dict[str, str | None] = {"vendor": None, "pid": None, "serial_number": None,
                                     "software": version}  # fmt: skip
    if source is not None:
        values = {"vendor": source.mfg_name, "pid": source.model_name,
                  "serial_number": source.serial_number,
                  "software": version or source.software_rev}  # fmt: skip
    gone = MissingReason.BLANK if source else (found.reason or MissingReason.NOT_FOUND)
    reasons = {name: gone for name, value in values.items() if value is None}
    enterprise = enterprise_number(system.object_id)
    if enterprise is None:
        reasons["enterprise_number"] = system.reasons.get("object_id", MissingReason.NOT_FOUND)
    chassis = enterprise_number(source.vendor_type if source else None)
    if chassis is None:  # never "left blank": the last read may be older than this column
        reasons["chassis_number"] = MissingReason.NOT_FOUND if source else gone
    return ObservedIdentity(values["vendor"], values["pid"], values["serial_number"], enterprise,
                            chassis, values["software"], reasons)  # fmt: skip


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
