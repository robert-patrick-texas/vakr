"""What a device reports of its hardware, and what hirdir declares of it (ADR-038).

vakr keeps what a device reports: the system group (DISC-004), ENTITY-MIB's
chassis(3) and stack(11) entries, and on a Cisco stack each member switch.
These are observations: nothing in vakr edits them, and nothing in the
inventory changes because of them. hirdir's declared fields (vendor, model,
serial number, a stack's expected members) come from the bundle and are kept
read-only beside them, so a difference can be shown and reported (P-336).

A stack's members are entries of one device, never devices: a stack has one
management plane and one address. ``vakr.domain.observed`` derives these
records from the stored values of the object sets.

Dependencies:
    dataclasses, enum, uuid: Frozen records.
    vakr.domain.checks, errors: Invariant checks.

Safety:
    Pure. Serial numbers identify hardware, not people; never a credential.

Example:
    >>> StackRole.from_mib(1), SwitchState.from_mib(4)
    (<StackRole.MASTER: 'master'>, <SwitchState.READY: 'ready'>)
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from uuid import UUID

from vakr.domain.checks import require_instance, require_int, require_name, require_uuid
from vakr.domain.errors import ValidationError
from vakr.domain.set_values import MissingReason

MAX_DECLARED_MEMBERS = 100
"""Declared members of one stack, as hirdir takes at most 100 observed ones (E.46)."""


class EntityClass(IntEnum):
    """The ENTITY-MIB classes vakr keeps (IANAPhysicalClass, RFC 6933)."""

    CHASSIS = 3
    STACK = 11


class StackRole(StrEnum):
    """A switch's role in a Cisco stack (CISCO-STACKWISE-MIB ``cswSwitchRole``)."""

    MASTER = "master"
    MEMBER = "member"
    NOT_MEMBER = "not_member"
    STANDBY = "standby"

    @classmethod
    def from_mib(cls, number: int | None) -> StackRole | None:
        """Map the MIB's number to a role.

        Args:
            number: 1 to 4, or ``None``.

        Returns:
            StackRole | None: The role; ``None`` for an unknown number.

        Raises:
            None
        """
        return _ROLES.get(number) if number is not None else None


_ROLES = {1: StackRole.MASTER, 2: StackRole.MEMBER, 3: StackRole.NOT_MEMBER, 4: StackRole.STANDBY}


class SwitchState(StrEnum):
    """A stack member's state (CISCO-STACKWISE-MIB ``cswSwitchState``, 1 to 11)."""

    WAITING = "waiting"
    PROGRESSING = "progressing"
    ADDED = "added"
    READY = "ready"
    SDM_MISMATCH = "sdm_mismatch"
    VER_MISMATCH = "ver_mismatch"
    FEATURE_MISMATCH = "feature_mismatch"
    NEW_MASTER_INIT = "new_master_init"
    PROVISIONED = "provisioned"
    INVALID = "invalid"
    REMOVED = "removed"

    @classmethod
    def from_mib(cls, number: int | None) -> SwitchState | None:
        """Map the MIB's number to a state.

        Args:
            number: 1 to 11, or ``None``.

        Returns:
            SwitchState | None: The state; ``None`` for an unknown number.

        Raises:
            None
        """
        states = list(cls)
        return states[number - 1] if number is not None and 1 <= number <= len(states) else None


class PortState(StrEnum):
    """A stack port's state (CISCO-STACKWISE-MIB ``cswStackPortOperStatus``, 1 to 3)."""

    UP = "up"
    DOWN = "down"
    FORCED_DOWN = "forced_down"


@dataclass(frozen=True, slots=True)
class SystemGroup:
    """The system group as discovery last read it (DISC-004); ``None`` where not answered.

    A blank answer is ``None`` too, with the reason ``blank`` (E.46 #5).

    Attributes:
        descr: ``sysDescr.0``.
        object_id: ``sysObjectID.0``, dotted decimal.
        name: ``sysName.0``.
        contact: ``sysContact.0``.
        location: ``sysLocation.0``.
        reasons: For each field that is ``None``, why (DISC-008).
    """

    descr: str | None = None
    object_id: str | None = None
    name: str | None = None
    contact: str | None = None
    location: str | None = None
    reasons: Mapping[str, MissingReason] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class HardwareEntry:
    """One chassis(3) or stack(11) entry of ENTITY-MIB's physical table.

    Text fields are ``None`` when the device left them out or blank.

    Attributes:
        index: ``entPhysicalIndex``: the row, valid until the device restarts.
        entity_class: Chassis or stack.
        descr: ``entPhysicalDescr``.
        name: ``entPhysicalName``.
        model_name: ``entPhysicalModelName``: on Cisco, the PID.
        serial_number: ``entPhysicalSerialNum``.
        software_rev: ``entPhysicalSoftwareRev``.
        hardware_rev: ``entPhysicalHardwareRev``.
        mfg_name: ``entPhysicalMfgName``: the maker's name.
        contained_in: ``entPhysicalContainedIn``: the parent's index; 0 for none.
        position: ``entPhysicalParentRelPos``: the position in the parent; -1 for none.
        vendor_type: ``entPhysicalVendorType``: the maker's own code for the part, an OID.
    """

    index: int
    entity_class: EntityClass
    descr: str | None = None
    name: str | None = None
    model_name: str | None = None
    serial_number: str | None = None
    software_rev: str | None = None
    hardware_rev: str | None = None
    mfg_name: str | None = None
    contained_in: int | None = None
    position: int | None = None
    vendor_type: str | None = None


@dataclass(frozen=True, slots=True)
class StackMember:
    """One member switch of a stack: an entry of one device, never a device.

    Attributes:
        switch_number: ``cswSwitchNumCurrent``; on Cisco the first number of its
            interfaces' names.
        entity_index: The member's chassis row in ENTITY-MIB.
        serial_number: Its chassis's serial number.
        model: Its chassis's model name (the PID).
        role: Its role.
        state: Its state.
        mac: Its MAC address, colon-separated hex.
        vendor: Its chassis's maker name (``entPhysicalMfgName``); the report to
            hirdir sends it for each member (P-336).
    """

    switch_number: int
    entity_index: int
    serial_number: str | None = None
    model: str | None = None
    role: StackRole | None = None
    state: SwitchState | None = None
    mac: str | None = None
    vendor: str | None = None

    @property
    def active(self) -> bool:
        """Whether this member is the active switch: the stack's master.

        Args:
            None

        Returns:
            bool: True for the master.

        Raises:
            None
        """
        return self.role is StackRole.MASTER


@dataclass(frozen=True, slots=True)
class DeclaredMember:
    """A member of a stack as hirdir records it (contract GroupMember).

    Attributes:
        hid: The unit's key in hirdir.
        position: Its number in the stack; never a key.
        role: The role meant for it: ``master``, ``active``, ``standby`` or ``member``.
        serial_number: Its serial number on record.
        pid: Its product ID on record.
        name: Its own name, where it has one.
    """

    hid: UUID | None = None
    position: int | None = None
    role: str | None = None
    serial_number: str | None = None
    pid: str | None = None
    name: str | None = None

    def __post_init__(self) -> None:
        """Validate the member.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        require_uuid(self.hid, "hid", optional=True)
        require_int(self.position, "position", minimum=0, optional=True)
        for key in ("role", "serial_number", "pid", "name"):
            require_name(getattr(self, key), key, optional=True)


@dataclass(frozen=True, slots=True)
class DeclaredHardware:
    """What hirdir declares of a device's hardware; read-only in vakr (ADR-038).

    Attributes:
        vendor: The maker's name, from hirdir's catalog.
        pid: The maker's product ID.
        model_name: The model's name for people.
        catalog_entry_hid: The model's catalog entry in hirdir.
        kind: What sort of thing the model is, such as ``hardware``.
        type: The model's type, from hirdir's editable list, such as ``switch``.
        function: What the device does, from hirdir's editable list, such as ``access``.
        serial_number: The serial number on record: the chassis's, or a stack's
            active member's.
        expected_members: For a stack: how many members it should have.
        members: For a stack: its members on record.
    """

    vendor: str | None = None
    pid: str | None = None
    model_name: str | None = None
    catalog_entry_hid: UUID | None = None
    kind: str | None = None
    type: str | None = None
    function: str | None = None
    serial_number: str | None = None
    expected_members: int | None = None
    members: tuple[DeclaredMember, ...] = ()

    def __post_init__(self) -> None:
        """Validate what hirdir declared.

        Args:
            None

        Returns:
            None

        Raises:
            ValidationError: If a field breaks its rule.
        """
        for key in ("vendor", "pid", "model_name", "kind", "type", "function", "serial_number"):
            require_name(getattr(self, key), key, optional=True)
        require_uuid(self.catalog_entry_hid, "catalog_entry_hid", optional=True)
        require_int(self.expected_members, "expected_members", minimum=1,
                    maximum=MAX_DECLARED_MEMBERS, optional=True)  # fmt: skip
        if not isinstance(self.members, tuple) or len(self.members) > MAX_DECLARED_MEMBERS:
            raise ValidationError(f"members holds at most {MAX_DECLARED_MEMBERS}", field="members")
        for member in self.members:
            require_instance(member, DeclaredMember, "members")
