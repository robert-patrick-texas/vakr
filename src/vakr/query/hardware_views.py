"""What a device reports of its hardware, beside what hirdir declares: the API's shapes (ADR-038).

``GET /api/v1/devices/{uuid}/hardware`` and ``vakr device hardware`` answer
a ``HardwareView``: the system group, ENTITY-MIB's chassis(3) and stack(11)
entries, the observed form beside the declared ``form``, a stack's members,
the observed vendor, PID and serial number, the model recognized from the
catalog (E.47), hirdir's declared hardware, each difference between the two,
and each stack port's state (E.46 #44 to #53, #65). A missing value is ``null``,
and its field's name is a key of ``reasons`` with a ``MissingReason``
(DISC-008): never an empty string or a zero. The shapes are explicit
allowlists, as in ``vakr.api.schemas`` (API-004).

Dependencies:
    dataclasses, datetime, uuid: Frozen records; vakr.domain: enums and reasons.

Safety:
    Text that a device reports is untrusted: the store bounds it at 1,024
    characters (E.46), and every front end escapes it where it shows it.

Example:
    >>> HardwareDifference("pid", None, "C9300-48P", "C9300-24P").member is None
    True
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from vakr.domain.enums import DeviceForm
from vakr.domain.hardware import PortState, StackRole, SwitchState
from vakr.domain.model_catalog import MatchedBy
from vakr.domain.set_values import MissingReason, ReadOutcome

type Reasons = dict[str, MissingReason]


@dataclass(frozen=True, slots=True)
class SystemOut:
    """The system group as discovery last read it (DISC-004).

    Attributes:
        descr: ``sysDescr``.
        object_id: ``sysObjectID``, dotted decimal.
        name: ``sysName``.
        contact: ``sysContact``.
        location: ``sysLocation``.
        reasons: Why each ``null`` field is missing.
    """

    descr: str | None
    object_id: str | None
    name: str | None
    contact: str | None
    location: str | None
    reasons: Reasons


@dataclass(frozen=True, slots=True)
class EntryOut:
    """One chassis(3) or stack(11) entry of ENTITY-MIB's physical table.

    Attributes:
        index: ``entPhysicalIndex``: where the row is now, never identity.
        entity_class: ``chassis`` or ``stack``.
        descr: ``entPhysicalDescr``.
        name: ``entPhysicalName``.
        model_name: ``entPhysicalModelName``: on Cisco, the PID.
        serial_number: ``entPhysicalSerialNum``.
        software_rev: ``entPhysicalSoftwareRev``.
        hardware_rev: ``entPhysicalHardwareRev``.
        mfg_name: ``entPhysicalMfgName``.
        contained_in: The parent's index; 0 for none.
        position: The position in the parent; -1 for none.
        reasons: Why each ``null`` text field is missing.
    """

    index: int
    entity_class: str
    descr: str | None
    name: str | None
    model_name: str | None
    serial_number: str | None
    software_rev: str | None
    hardware_rev: str | None
    mfg_name: str | None
    contained_in: int | None
    position: int | None
    reasons: Reasons


@dataclass(frozen=True, slots=True)
class MemberOut:
    """One member switch of a stack: an entry of the device, never a device.

    Attributes:
        switch_number: Its number; on Cisco the first number of its interfaces' names.
        entity_index: Its chassis row in ENTITY-MIB.
        role: ``master``, ``standby``, ``member`` or ``not_member``.
        state: Its state, such as ``ready`` or ``provisioned``.
        active: Whether it is the active switch: the master.
        model: Its chassis's model name (the PID).
        serial_number: Its chassis's serial number.
        vendor: Its chassis's maker name.
        mac: Its MAC address, colon-separated hex.
        reasons: Why each ``null`` field is missing.
    """

    switch_number: int
    entity_index: int
    role: StackRole | None
    state: SwitchState | None
    active: bool
    model: str | None
    serial_number: str | None
    vendor: str | None
    mac: str | None
    reasons: Reasons


@dataclass(frozen=True, slots=True)
class StackPortOut:
    """One stack port of a Cisco stack and its state (CISCO-STACKWISE-MIB, E.46 #65).

    Attributes:
        if_index: How the device keys the port: never identity (invariant 6).
        interface: The name of the interface with this ``ifIndex`` in vakr's last
            discovery, for display only.
        member: The switch number that the interface's name gives (E.46 #12).
        state: ``up``, ``down`` or ``forced_down``.
        reasons: Why each ``null`` field is missing.
    """

    if_index: int
    interface: str | None
    member: int | None
    state: PortState | None
    reasons: Reasons


@dataclass(frozen=True, slots=True)
class IdentityOut:
    """What the device says it is: from its chassis, or a stack's active member.

    Attributes:
        vendor: The maker's name (``entPhysicalMfgName``).
        pid: The model name (``entPhysicalModelName``).
        serial_number: The serial number (``entPhysicalSerialNum``).
        enterprise_number: The arc after ``1.3.6.1.4.1.`` in ``sysObjectID``.
        reasons: Why each ``null`` field is missing.
    """

    vendor: str | None
    pid: str | None
    serial_number: str | None
    enterprise_number: int | None
    reasons: Reasons


@dataclass(frozen=True, slots=True)
class ModelOut:
    """The model that vakr recognizes from the catalog (ADR-038 phase 1b, E.47 #3).

    Attributes:
        catalog_entry_hid: The model's entry: the device's ``observed_catalog_entry_hid``.
        vendor: The vendor's name in the catalog, from the enterprise number.
        pid: The model's PID in the catalog.
        model_name: The model's name for people.
        matched_by: ``pid``, ``alias`` or ``sys_object_id``.
        reasons: Why each ``null`` field is missing.
    """

    catalog_entry_hid: UUID | None
    vendor: str | None
    pid: str | None
    model_name: str | None
    matched_by: MatchedBy | None
    reasons: Reasons


@dataclass(frozen=True, slots=True)
class DeclaredMemberOut:
    """A member of a stack as hirdir records it.

    Attributes:
        hid: The unit's key in hirdir.
        position: Its number in the stack.
        role: The role meant for it.
        serial_number: Its serial number on record.
        pid: Its product ID on record.
        name: Its own name.
    """

    hid: UUID | None
    position: int | None
    role: str | None
    serial_number: str | None
    pid: str | None
    name: str | None


@dataclass(frozen=True, slots=True)
class DeclaredOut:
    """What hirdir declares of the hardware; read-only, ``null`` where hirdir gives none.

    Attributes:
        vendor: The maker's name.
        pid: The product ID.
        model_name: The model's name for people.
        catalog_entry_hid: The model's catalog entry in hirdir.
        kind: What sort of thing the model is.
        type: The model's type, such as ``switch``.
        function: What the device does, such as ``access``.
        serial_number: The serial number on record.
        expected_members: For a stack: how many members it should have.
        members: For a stack: its members on record.
    """

    vendor: str | None
    pid: str | None
    model_name: str | None
    catalog_entry_hid: UUID | None
    kind: str | None
    type: str | None
    function: str | None
    serial_number: str | None
    expected_members: int | None
    members: tuple[DeclaredMemberOut, ...]


@dataclass(frozen=True, slots=True)
class HardwareDifference:
    """One value that hirdir declares and the device reports otherwise (E.46).

    Attributes:
        field: ``form``, ``vendor``, ``model``, ``pid``, ``serial_number`` or ``members``.
        member: The stack member's number, or ``null`` for the device.
        declared: What hirdir says.
        observed: What the device reports.
    """

    field: str
    member: int | None
    declared: str
    observed: str


@dataclass(frozen=True, slots=True)
class SetReadOut:
    """When discovery last read one set from the device, and how it went.

    Attributes:
        set_name: ``system``, ``entity-physical`` or ``cisco-stackwise``.
        read_at: When the read began (UTC).
        outcome: ``complete``, ``partial``, ``unsupported`` or ``failed``.
    """

    set_name: str
    read_at: datetime
    outcome: ReadOutcome


@dataclass(frozen=True, slots=True)
class HardwareView:
    """``GET /api/v1/devices/{uuid}/hardware``: a device's hardware, observed and declared.

    Attributes:
        device_id: The device.
        name: Its display name.
        source: The inventory source that declares its hardware, such as ``hirdir``;
            ``null`` when none does.
        form: The form hirdir declares.
        observed_form: The form the device reports.
        system: The system group.
        entries: The chassis and stack entries, by index.
        members: A stack's members, by switch number; empty without the switch table.
        stack_ports: A stack's ports, by member, then ``ifIndex``; empty without the port table.
        identity: The observed vendor, PID and serial number.
        model: The model that vakr recognizes from the catalog.
        declared: hirdir's declared hardware.
        differences: Each value declared and reported otherwise. A missing value
            differs from nothing (E.46 #48 to #50).
        reads: The last read of each set, by set name.
        reasons: Why ``observed_form`` is ``null``, or why ``entries`` is empty.
    """

    device_id: UUID
    name: str
    source: str | None
    form: DeviceForm | None
    observed_form: DeviceForm | None
    system: SystemOut
    entries: tuple[EntryOut, ...]
    members: tuple[MemberOut, ...]
    stack_ports: tuple[StackPortOut, ...]
    identity: IdentityOut
    model: ModelOut
    declared: DeclaredOut
    differences: tuple[HardwareDifference, ...]
    reads: tuple[SetReadOut, ...]
    reasons: Reasons
