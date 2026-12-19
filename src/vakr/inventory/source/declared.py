"""What hirdir declares of a device's hardware, read from a bundle (ADR-038, E.46 #10, #31).

A device of the bundle gives its model and the serial number on record. A stack is
one device and one device group with the same ``id`` (hirdir's Integrations page):
the group gives ``expected_members`` and ``members``, the units of the stack. vakr
keeps a copy, read-only, to show and to report a difference. As for every field of
hirdir's, ``null`` clears vakr's copy, and a field left out keeps it (E.43 #4). A device
whose form is given and is not a stack has no members (E.46 #32).

Dependencies:
    dataclasses, uuid: Frozen records and keys.
    vakr.domain.hardware: What vakr stores.
    vakr.inventory.source.rows, values: Reading the bundle.

Safety:
    Pure. The reader checks the format: lengths, numbers and keys. vakr's own rules
    for a name are checked when the copy is made (``declared``): a device that breaks
    one waits, and the others go on.

Example:
    >>> said = SourceHardware(pid="C9300-48P", given=frozenset({"pid"}))
    >>> copy = declared(said, DeclaredHardware(pid="C9300-24P", vendor="Cisco"))
    >>> copy.pid, copy.vendor
    ('C9300-48P', 'Cisco')
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from uuid import UUID

from vakr.domain.hardware import DeclaredHardware, DeclaredMember
from vakr.inventory.source.rows import Row
from vakr.inventory.source.values import MAX_ID, hid, word

TEXTS = {"vendor": 200, "pid": 100, "model_name": 200, "kind": MAX_ID, "type": 100,
         "function": 100, "serial_number": 100}  # fmt: skip
"""The declared texts of a device, each with its longest length in the format."""
STACK = ("expected_members", "members")
"""What the device group of a stack gives."""
GROUP_FIELDS = frozenset({
    "id", "hid", "origin", "external_ids", "updated_at", "record_status", "registrations",
    "name", "type", "managed_as", *STACK,
})  # fmt: skip
MEMBER_FIELDS = frozenset({"id", "hid", "name", "role", "position", "serial_number", "pid"})


@dataclass(frozen=True, slots=True)
class SourceMember:
    """One unit of a stack, as hirdir records it (the format's GroupMember).

    Attributes:
        hid: The unit's key in hirdir.
        position: Its number in the stack; never a key.
        role: The role meant for it.
        serial_number: Its serial number on record.
        pid: Its product ID on record.
        name: Its own name, if it has one.
    """

    hid: str | None = None
    position: int | None = None
    role: str | None = None
    serial_number: str | None = None
    pid: str | None = None
    name: str | None = None


@dataclass(frozen=True, slots=True)
class SourceHardware:
    """What a bundle declares of one device's hardware.

    Attributes:
        vendor: The maker's name.
        pid: The maker's product ID.
        model_name: The model's name for people.
        catalog_entry_hid: The model's catalog entry in hirdir.
        kind: What sort of thing the model is.
        type: The model's type.
        function: What the device does.
        serial_number: The serial number on record.
        expected_members: For a stack: how many members it should have.
        members: For a stack: its units on record.
        given: The fields that the bundle gives, with a value or as ``null``.
    """

    vendor: str | None = None
    pid: str | None = None
    model_name: str | None = None
    catalog_entry_hid: str | None = None
    kind: str | None = None
    type: str | None = None
    function: str | None = None
    serial_number: str | None = None
    expected_members: int | None = None
    members: tuple[SourceMember, ...] = ()
    given: frozenset[str] = frozenset()


def read_stacks(top: Row) -> dict[str, tuple[Row, frozenset[str]]]:
    """Find the device group of each stack. Clusters come later (ADR-038).

    Args:
        top: The bundle.

    Returns:
        dict[str, tuple[Row, frozenset[str]]]: Each stack group and the stack fields that it
        gives, by its ``id``, which is its device's.

    Raises:
        BundleError: If a group breaks the format where vakr reads it.
    """
    stacks = {}
    for row in top.rows("device_groups"):
        row.note_unknown(GROUP_FIELDS)
        if word(row, "type") == "stack":
            stacks[row.required("id", MAX_ID)] = (row, row.given(frozenset(STACK)))
    return stacks


def read_hardware(row: Row, stack: tuple[Row, frozenset[str]] | None) -> SourceHardware:
    """Read what a device declares of its hardware, and its stack's units.

    Args:
        row: The device.
        stack: Its stack group and the fields that the group gives, if it has one.

    Returns:
        SourceHardware: The fields, and those given.

    Raises:
        BundleError: If a field breaks the format.
    """
    texts = {name: row.text(name, limit) for name, limit in TEXTS.items()}
    given = row.given(frozenset({*TEXTS, "catalog_entry_hid"}))
    group, count, members = None, None, ()
    if stack is not None:
        group, stack_given = stack
        given |= stack_given
        count = _number(group, "expected_members", 1)
        members = tuple(_member(one) for one in group.rows("members"))
    elif "form" in row.given(frozenset({"form"})) and word(row, "form") != "stack":
        given |= frozenset(STACK)  # a device that is no stack has no members
    return SourceHardware(**texts, catalog_entry_hid=hid(row, "catalog_entry_hid"),
                          expected_members=count, members=members, given=given)  # fmt: skip


def _member(row: Row) -> SourceMember:
    """Read one unit of a stack.

    Args:
        row: The unit.

    Returns:
        SourceMember: The unit.

    Raises:
        BundleError: If a field breaks the format.
    """
    row.note_unknown(MEMBER_FIELDS)
    row.required("id", MAX_ID)
    return SourceMember(hid(row), _number(row, "position", 0), row.text("role", MAX_ID),
                        row.text("serial_number", TEXTS["serial_number"]),
                        row.text("pid", TEXTS["pid"]), row.text("name", 200))  # fmt: skip


def _number(row: Row, name: str, least: int) -> int | None:
    """Read a whole number that may be ``null``.

    Args:
        row: The object.
        name: The field.
        least: The smallest value that the format takes.

    Returns:
        int | None: The number; ``None`` when it is left out or ``null``.

    Raises:
        BundleError: If it is not a whole number of at least ``least``.
    """
    value = row.value(name)
    if value is not None and (isinstance(value, bool) or not isinstance(value, int)
                              or value < least):  # fmt: skip
        raise row.error(name, f"must be a whole number of at least {least}")
    return value


def declared(said: SourceHardware, had: DeclaredHardware) -> DeclaredHardware:
    """Return vakr's copy of what hirdir declares: a field left out keeps its value (E.43 #4).

    Args:
        said: What the bundle declares.
        had: vakr's copy so far.

    Returns:
        DeclaredHardware: The new copy.

    Raises:
        ValidationError: If a text breaks a rule of vakr's, or a stack has too many members.
    """
    members = tuple(DeclaredMember(UUID(m.hid) if m.hid else None, m.position, m.role,
                                   m.serial_number, m.pid, m.name)
                    for m in said.members)  # fmt: skip
    new: Mapping[str, object] = {
        **{name: getattr(said, name) for name in TEXTS}, "expected_members": said.expected_members,
        "catalog_entry_hid": UUID(said.catalog_entry_hid) if said.catalog_entry_hid else None,
        "members": members,
    }  # fmt: skip
    return replace(had, **{name: value for name, value in new.items() if name in said.given})


def declared_pairs(had: DeclaredHardware, said: DeclaredHardware
                   ) -> list[tuple[str, object, object]]:  # fmt: skip
    """List what a plan shows of a change of the declared hardware.

    Args:
        had: vakr's copy.
        said: The new copy.

    Returns:
        list[tuple[str, object, object]]: ``(field, old, new)`` for the plan's details.

    Raises:
        None
    """
    pairs: list[tuple[str, object, object]] = [
        (f"hirdir's {name.replace('_', ' ')}", getattr(had, name), getattr(said, name))
        for name in (*TEXTS, "catalog_entry_hid", "expected_members")
    ]
    if had.members != said.members:
        pairs.append(("hirdir's stack members", _units(had), _units(said)))
    return pairs


def _units(found: DeclaredHardware) -> str:
    """Name the units of a stack on record, by number, for a plan.

    Args:
        found: A copy of the declared hardware.

    Returns:
        str: Such as ``1 FOC0000A101, 2 FOC0000A102``; at most ten, then how many more.

    Raises:
        None
    """
    shown = [f"{m.position if m.position is not None else '?'} {m.serial_number or '-'}"
             for m in found.members[:10]]  # fmt: skip
    more = len(found.members) - len(shown)
    return ", ".join(shown) + (f" and {more} more" if more else "") if shown else "none"
