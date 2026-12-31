"""Derive what a device reports of its hardware from the stored object-set values (ADR-038).

One place for the rules that turn the rows of the ``system``,
``entity-physical`` and ``cisco-stackwise`` sets into records: the system
group; the chassis(3) and stack(11) entries; the observed form; a stack's
members, joined with their chassis rows for serial and model (CISCO-STACKWISE-MIB
indexes its switch table by ``entPhysicalIndex``); the active switch; and each
stack port's state. ``vakr.domain.observed_identity`` adds the vendor, PID
and serial number, the member an interface is on, and ``device_hardware``,
which derives them all at once.

A value that is missing is ``None`` with a reason, never an empty string or a
zero (invariant 1, DISC-008). A stack's identity comes from its active member,
never from a guess at one of its chassis.

Dependencies:
    vakr.domain.enums, hardware, object_sets, set_values: The records.

Safety:
    Pure.

Example:
    >>> observed_form(ObservedHardware()) is None, missing(None).value
    (True, 'not_read')
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from vakr.domain.enums import DeviceForm
from vakr.domain.hardware import (
    EntityClass,
    HardwareEntry,
    PortState,
    StackMember,
    StackRole,
    SwitchState,
    SystemGroup,
)
from vakr.domain.object_sets import SCALAR_INDEX
from vakr.domain.set_values import MissingReason, ReadOutcome, StoredSet

SYSTEM_OBJECTS = ("sys_descr", "sys_object_id", "sys_name", "sys_contact", "sys_location")
"""The ``system`` set's objects: DISC-004's values but ``sysUpTime``, in ``SystemGroup`` order."""
_SYSTEM_PAIRS = tuple(zip(("descr", "object_id", "name", "contact", "location"), SYSTEM_OBJECTS,
                          strict=True))  # fmt: skip
"""Each ``SystemGroup`` field with its object in the ``system`` set."""
_UNKNOWN_CODE = "0.0"  # entPhysicalVendorType where the maker gives no code (RFC 6933)
_PORT_STATES = {1: PortState.UP, 2: PortState.DOWN, 3: PortState.FORCED_DOWN}


@dataclass(frozen=True, slots=True)
class ObservedHardware:
    """The chassis and stack entries a device reports, or why there are none.

    Attributes:
        entries: Chassis(3) and stack(11) entries by ``entPhysicalIndex``.
        reason: Why ``entries`` is empty; ``None`` when it is not.
    """

    entries: tuple[HardwareEntry, ...] = ()
    reason: MissingReason | None = None


def number(text: str | None) -> int | None:
    """Read a stored value of an integer syntax as a number.

    Args:
        text: Stored text, or ``None``.

    Returns:
        int | None: The number; ``None`` for no text or text that is no integer.

    Raises:
        None
    """
    try:
        return None if text is None else int(text)
    except ValueError:
        return None


def _rows(stored: StoredSet | None) -> dict[str, dict[str, str]]:
    """Group a set's values by row index, then by object.

    Args:
        stored: The set, or ``None``.

    Returns:
        dict[str, dict[str, str]]: Row index to object name to value text.

    Raises:
        None
    """
    rows: dict[str, dict[str, str]] = {}
    for value in stored.values if stored else ():
        rows.setdefault(value.row_index, {})[value.object_name] = value.value
    return rows


def _text(row: Mapping[str, str], name: str) -> str | None:
    """Return a text value; a blank one is ``None`` (ENTITY-MIB's zero-length "unknown").

    Args:
        row: Object name to value.
        name: The object.

    Returns:
        str | None: The text, or ``None``.

    Raises:
        None
    """
    text = row.get(name)
    return text if text and text.strip() else None


def missing(stored: StoredSet | None) -> MissingReason | None:
    """Say why a set holds no values, from its last read.

    Args:
        stored: The set, or ``None`` when it was never read.

    Returns:
        MissingReason | None: The reason; ``None`` when it holds values.

    Raises:
        None
    """
    if stored is None:
        return MissingReason.NOT_READ
    if stored.values:
        return None
    read = stored.read
    if read.outcome is ReadOutcome.FAILED or read.failed:
        return MissingReason.READ_FAILED
    if read.outcome is ReadOutcome.UNSUPPORTED or read.unsupported:
        return MissingReason.UNSUPPORTED
    return MissingReason.NOT_FOUND  # it answered, and held no row to keep


def value_reason(stored: StoredSet | None, name: str, raw: str | None) -> MissingReason:
    """Say why one object's value is missing (DISC-008).

    Args:
        stored: The set, or ``None`` when it was never read.
        name: The object.
        raw: Its stored text: a blank answer, or ``None`` when there is none.

    Returns:
        MissingReason: ``blank`` for a blank answer, else from the set's last read.

    Raises:
        None
    """
    if raw is not None:
        return MissingReason.BLANK
    if stored is not None and name in stored.read.failed:
        return MissingReason.READ_FAILED
    if stored is not None and name in stored.read.unsupported:
        return MissingReason.UNSUPPORTED
    return missing(stored) or MissingReason.NOT_FOUND


def system_group(stored: StoredSet | None) -> SystemGroup:
    """Return the system group from the ``system`` set's values.

    Args:
        stored: The set, or ``None``.

    Returns:
        SystemGroup: The values; ``None``, with the reason, where not answered or blank.

    Raises:
        None
    """
    row = _rows(stored).get(SCALAR_INDEX, {})
    texts = {key: _text(row, name) for key, name in _SYSTEM_PAIRS}
    reasons = {key: value_reason(stored, name, row.get(name)) for key, name in _SYSTEM_PAIRS
               if texts[key] is None}  # fmt: skip
    return SystemGroup(**texts, reasons=reasons)


def hardware(stored: StoredSet | None) -> ObservedHardware:
    """Return the chassis(3) and stack(11) entries of the ``entity-physical`` set.

    Args:
        stored: The set, or ``None``.

    Returns:
        ObservedHardware: The entries, ordered by index; or none and why.

    Raises:
        None
    """
    entries = []
    for index, row in _rows(stored).items():
        at, kind = number(index), number(row.get("class"))
        if at is None or kind not in {c.value for c in EntityClass}:
            continue
        code = _text(row, "vendor_type")
        entries.append(HardwareEntry(
            at, EntityClass(kind), _text(row, "descr"), _text(row, "name"),
            _text(row, "model_name"), _text(row, "serial_num"), _text(row, "software_rev"),
            _text(row, "hardware_rev"), _text(row, "mfg_name"), number(row.get("contained_in")),
            number(row.get("parent_rel_pos")),
            None if code == _UNKNOWN_CODE else code))  # fmt: skip
    entries.sort(key=lambda e: e.index)
    reason = None if entries else (missing(stored) or MissingReason.NOT_FOUND)
    return ObservedHardware(tuple(entries), reason)


def observed_form(found: ObservedHardware) -> DeviceForm | None:
    """Return the form the device reports: more than one chassis is a stack (E.46 #11).

    A Catalyst 9300 alone reports a stack(11) entry with one chassis: it is
    ``single`` (the Architect, 2026-12-19).

    Args:
        found: The entries.

    Returns:
        DeviceForm | None: ``stack`` for two chassis or more, ``single`` for one, else ``None``.

    Raises:
        None
    """
    chassis = [e for e in found.entries if e.entity_class is EntityClass.CHASSIS]
    if len(chassis) > 1:
        return DeviceForm.STACK
    return DeviceForm.SINGLE if found.entries else None


def stack_members(found: ObservedHardware, stored: StoredSet | None) -> tuple[StackMember, ...]:
    """Return a stack's members from the ``cisco-stackwise`` set, with their chassis's values.

    Args:
        found: The ENTITY-MIB entries, for each member's serial number and model.
        stored: The ``cisco-stackwise`` set, or ``None``.

    Returns:
        tuple[StackMember, ...]: The members by switch number; empty without the set. A
        switch number that two rows give is a conflict, and neither row is a member (E.46 #12).

    Raises:
        None
    """
    chassis = {e.index: e for e in found.entries}
    members = []
    for index, row in _rows(stored).items():
        switch, entity = number(row.get("switch_number")), number(index)
        if switch is None or entity is None:
            continue
        mine = chassis.get(entity)
        members.append(StackMember(
            switch, entity, mine.serial_number if mine else None,
            mine.model_name if mine else None, StackRole.from_mib(number(row.get("role"))),
            SwitchState.from_mib(number(row.get("state"))), _text(row, "mac"),
            mine.mfg_name if mine else None))  # fmt: skip
    numbers = Counter(m.switch_number for m in members)
    return tuple(sorted((m for m in members if numbers[m.switch_number] == 1),
                        key=lambda m: m.switch_number))  # fmt: skip


def active_member(members: Sequence[StackMember]) -> StackMember | None:
    """Return the active switch: the stack's master.

    Args:
        members: The members.

    Returns:
        StackMember | None: The one master; ``None`` for none, or for two.

    Raises:
        None
    """
    masters = [m for m in members if m.active]
    return masters[0] if len(masters) == 1 else None


def stack_ports(stored: StoredSet | None) -> tuple[tuple[int, PortState | None], ...]:
    """Return each stack port's state, by the port's ``ifIndex`` (display only, never identity).

    Args:
        stored: The ``cisco-stackwise`` set, or ``None``.

    Returns:
        tuple[tuple[int, PortState | None], ...]: ``(ifIndex, state)``, by ``ifIndex``.

    Raises:
        None
    """
    found = []
    for index, row in _rows(stored).items():
        if (if_index := number(index)) is not None and "port_state" in row:
            found.append((if_index, _PORT_STATES.get(number(row["port_state"]) or 0)))
    return tuple(sorted(found, key=lambda p: p[0]))
