"""Who may change which field of a record that an inventory source manages (META-020, E.43).

A file manages a whole record: nobody else changes it (META-008). A source,
such as hirdir, decides a fixed list of fields and leaves the rest to an
admin. On an interface it decides the circuit alone, whoever manages the
interface, and only while the circuit has a key there (``circuit_hid``).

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

from dataclasses import replace
from typing import Any

from vakr.domain.enums import AdminState, ManagedByKind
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
        return record.annotation == replace(was, **circuit) and not _differs(
            stored, record, frozenset({"comment", "tags"})
        )
    closed = CIRCUIT_FIELDS if was.circuit_hid is not None else CIRCUIT_KEYS
    return stored.managed_by.permits(writer) and not _differs(was, now, closed)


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
    if writer.is_source or not owner.is_source:
        kept = KEPT.get(type(stored), frozenset())
        return owner.permits(writer) and (writer.is_source or not _differs(stored, record, kept))
    if writer.kind is not ManagedByKind.API or _differs(
        stored, record, DECIDED.get(type(stored), frozenset())
    ):
        return False
    # Only the source retires its device or takes it up again (E.43).
    ended = isinstance(stored, Device) and stored.own_admin_state is not record.own_admin_state
    return not ended or AdminState.RETIRED not in (stored.own_admin_state, record.own_admin_state)
