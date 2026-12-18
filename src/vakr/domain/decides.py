"""Who may change which field of a record that an inventory source manages (META-020, E.43).

A file manages a whole record: nobody else changes it (META-008), apart
from vakr's own state of a device, a running status that a person sets on
any device (ADR-040). The file writes its state into the source layer
(``from_source.admin_state``). A source, such as hirdir, decides a fixed list
of fields and leaves the rest to an admin. On an interface it decides the
circuit alone, whoever manages the interface, and only while the circuit has
a key there (``circuit_hid``).

Both metadata adapters ask ``permitted`` at each write, so no path around
the edit service can change what a source decides.

Dependencies:
    vakr.domain: The records and their owners.

Safety:
    Pure.

Example:
    >>> sorted(DECIDED[Site])
    ['code', 'hid', 'name', 'region_id', 'retired', 'time_zone']
"""

from dataclasses import fields, replace
from typing import Any

from vakr.domain.enums import AdminState, InterestClass, ManagedByKind
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device, Site
from vakr.domain.ownership import ManagedBy
from vakr.domain.regions import Region

KEPT: dict[type, frozenset[str]] = {
    Region: frozenset({"hid"}),
    Site: frozenset({"hid"}),
    Device: frozenset({"hid", "from_source"}),
}
"""Fields that only a source writes, also on a record that it does not manage."""

DECIDED: dict[type, frozenset[str]] = {
    Region: KEPT[Region] | {"name", "code", "parent_id", "retired"},
    Site: KEPT[Site] | {"name", "code", "region_id", "time_zone", "retired"},
    Device: KEPT[Device] | {"name", "poll_address", "site_id"},
}
"""Fields that a source decides on a record that it manages."""

NOT_STATE = frozenset(f.name for f in fields(Device)) - {"own_admin_state", "updated_at", "version"}
"""A device's fields apart from vakr's own state and the stamps of a write (ADR-040)."""

CIRCUIT_KEYS = frozenset({"circuit_hid", "carrier_hid"})
"""An annotation's keys in hirdir, which only a source writes."""

CIRCUIT_FIELDS = CIRCUIT_KEYS | {
    "carrier", "carrier_circuit_id", "enterprise_circuit_id", "circuit_type", "port_bps",
    "down_bps", "up_bps", "is_wan_circuit",
}  # fmt: skip
"""An annotation's fields that a source decides while the circuit has a key there."""


def _differs(stored: Any, record: Any, fields: frozenset[str]) -> bool:
    """Tell whether any of some fields changed.

    Args:
        stored: The current record.
        record: The new content.
        fields: The field names.

    Returns:
        bool: Whether one differs.

    Raises:
        None
    """
    return any(getattr(stored, f) != getattr(record, f) for f in fields)


def _interface(stored: Interface, record: Interface, writer: ManagedBy) -> bool:
    """Judge a write of an interface's own fields.

    Args:
        stored: The current interface.
        record: The new content.
        writer: The source making the change.

    Returns:
        bool: Whether the write is allowed.

    Raises:
        None
    """
    was, now = stored.annotation, record.annotation
    if writer.is_source:
        circuit = {f: getattr(now, f) for f in CIRCUIT_FIELDS}
        if was.interest is InterestClass.IGNORED and now.circuit_hid is not None:
            circuit["interest"] = None  # its circuit takes the Ignore back (E.45 #19)
        return record.annotation == replace(was, **circuit) and not _differs(
            stored, record, frozenset({"comment", "tags"})
        )
    closed = CIRCUIT_FIELDS if was.circuit_hid is not None else CIRCUIT_KEYS
    return stored.managed_by.permits(writer) and not _differs(was, now, closed)


def _kept_differs(stored: Any, record: Any, writer: ManagedBy) -> bool:
    """Tell whether a write changes a field that only a source writes.

    A file writes its own layer of a device's state, which is stored where
    hirdir's is (E.45 #2).

    Args:
        stored: The current record.
        record: The new content.
        writer: The source making the change; not a source here.

    Returns:
        bool: Whether one of ``KEPT`` differs.

    Raises:
        None
    """
    if isinstance(stored, Device) and writer.kind is ManagedByKind.FILE:
        said = replace(record.from_source, admin_state=stored.from_source.admin_state)
        record = replace(record, from_source=said)
    return _differs(stored, record, KEPT.get(type(stored), frozenset()))


def _ended(stored: Device, record: Device) -> bool:
    """Tell whether a write retires a device, or takes it up again, through vakr's own state.

    Args:
        stored: The current device.
        record: The new content.

    Returns:
        bool: Whether vakr's own state changes to or from ``retired``.

    Raises:
        None
    """
    states = (stored.own_admin_state, record.own_admin_state)
    return states[0] is not states[1] and AdminState.RETIRED in states


def permitted(stored: Any, record: Any, writer: ManagedBy) -> bool:
    """Tell whether a writer may replace a record with new content (META-008, META-020).

    Args:
        stored: The current record of any kind.
        record: The new content.
        writer: The source making the change.

    Returns:
        bool: Whether the write is allowed.

    Raises:
        None
    """
    if isinstance(stored, Interface):
        return _interface(stored, record, writer)
    owner = stored.managed_by
    api = writer.kind is ManagedByKind.API
    if isinstance(stored, Device) and api and not owner.permits(writer):
        # vakr's own state is open on every device; only its owner retires it (E.43, ADR-040).
        if not owner.is_source and _differs(stored, record, NOT_STATE):
            return False
        return not _ended(stored, record) and not _differs(stored, record, DECIDED[Device])
    if writer.is_source or not owner.is_source:
        kept = writer.is_source or not _kept_differs(stored, record, writer)
        return owner.permits(writer) and kept
    return api and not _differs(stored, record, DECIDED.get(type(stored), frozenset()))
