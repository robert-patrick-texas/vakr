"""An interface edit as an ``[[interface_annotations]]`` table (META-007, META-011, META-013).

Its keys, its parser, a stored annotation as a table, and the merge of a
change over it, where ``high_priority`` stands for ``interest``.

Dependencies:
    vakr.inventory.edits.fields: The parser of one edit table.

Safety:
    Pure.

Example:
    >>> merge_annotation({"interest": "secondary"}, {"high_priority": True})
    {'interest': 'primary'}
"""

from collections.abc import Mapping
from typing import Any

from vakr.domain.circuits import RATE_FIELDS, bps_to_mbps
from vakr.domain.interfaces import Interface
from vakr.inventory.edits.fields import parse_one
from vakr.inventory.model import AnnotationEntry

ANNOTATION_KEYS = ("interest", "high_priority", "sticky", "wan_circuit", "carrier",
                   "carrier_circuit_id", "enterprise_circuit_id", "circuit_type", *RATE_FIELDS,
                   "capacity_override_bps", "comment", "tags")  # fmt: skip
"""Annotation fields an edit may set (META-007, META-011, META-013)."""

_PLACEHOLDER = "-"  # an annotation table needs device and ifname; edits never use them


def parse_annotation(table: Mapping[str, Any], source: str = "annotation") -> AnnotationEntry:
    """Parse an annotation table with the ``[[interface_annotations]]`` rules.

    Args:
        table: The fields; ``None`` values are left out.
        source: Names the edit in messages.

    Returns:
        AnnotationEntry: The checked entry.

    Raises:
        InventoryError: Listing every problem by field.
    """
    full = {"device": _PLACEHOLDER, "ifname": _PLACEHOLDER} | dict(table)
    return parse_one("interface_annotations", full, source).annotations[0]


def annotation_table(iface: Interface, tags: tuple[str, ...]) -> dict[str, Any]:
    """Write a stored interface's owned fields as the table that would declare them.

    Args:
        iface: The interface.
        tags: Its vakr tag names (META-013), not the description-derived ones.

    Returns:
        dict[str, Any]: ``[[interface_annotations]]`` keys; unset fields are ``None``.

    Raises:
        None
    """
    a = iface.annotation
    return {
        "interest": a.interest.value, "sticky": a.sticky, "wan_circuit": a.is_wan_circuit,
        "carrier": a.carrier, "carrier_circuit_id": a.carrier_circuit_id,
        "enterprise_circuit_id": a.enterprise_circuit_id, "circuit_type": a.circuit_type,
        "port_mbps": bps_to_mbps(a.port_bps), "down_mbps": bps_to_mbps(a.down_bps),
        "up_mbps": bps_to_mbps(a.up_bps), "capacity_override_bps": a.capacity_override_bps,
        "public_dashboard_eligible": a.public_dashboard, "display_rank": a.display_rank,
        "comment": iface.comment, "tags": list(tags),
    }  # fmt: skip


def merge_annotation(stored: Mapping[str, Any], changes: Mapping[str, Any]) -> dict[str, Any]:
    """Merge a change over the stored annotation; ``high_priority`` is ``interest`` (META-011).

    The alias replaces the stored interest. When a change names both, both
    stay, so the parser refuses them if they disagree.

    Args:
        stored: ``annotation_table`` of the interface.
        changes: The fields that change.

    Returns:
        dict[str, Any]: The table to parse.

    Raises:
        None
    """
    merged = dict(stored) | dict(changes)
    high = changes.get("high_priority")
    if high is None:
        merged.pop("high_priority", None)
    elif isinstance(high, bool) and "interest" not in changes:
        merged["interest"] = "primary" if high else "secondary"
        del merged["high_priority"]
    return merged
