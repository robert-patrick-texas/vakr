"""An interface edit as an ``[[interface_annotations]]`` table (META-007, META-011, META-013).

Its keys, its parser, a stored annotation as a table, and the merge of a
change over it, where ``high_priority`` stands for ``interest``.

Dependencies:
    vakr.inventory.edits.fields: The parser of one edit table.

Safety:
    Pure.

Example:
    >>> merge_annotation({"interest": "secondary"}, {"high_priority": True})
    {'interest': 'high'}
"""

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from vakr.domain.circuits import RATE_FIELDS, bps_to_mbps, lone_rate
from vakr.domain.enums import InterestClass
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.inventory.edits.fields import over, parse_one
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import AnnotationEntry
from vakr.inventory.plan_interfaces import type_problem, wanted_annotation

ANNOTATION_KEYS = ("interest", "high_priority", "sticky", "wan_circuit", "not_wan_circuit",
                   "carrier", "carrier_circuit_id", "enterprise_circuit_id", "circuit_type",
                   *RATE_FIELDS, "capacity_override_bps", "comment", "tags")  # fmt: skip
"""Annotation fields an edit may set (META-007, META-011, META-013)."""

_PLACEHOLDER = "-"  # an annotation table needs device and ifname; edits never use them


def parse_annotation(table: Mapping[str, Any], source: str = "annotation") -> AnnotationEntry:
    """Parse an annotation table with the ``[[interface_annotations]]`` rules.

    One rate alone is not judged here: ``edited`` judges it when the change names a rate.

    Args:
        table: The fields; ``None`` values are left out.
        source: Names the edit in messages.

    Returns:
        AnnotationEntry: The checked entry.

    Raises:
        InventoryError: Listing every problem by field.
    """
    full = {"device": _PLACEHOLDER, "ifname": _PLACEHOLDER} | dict(table)
    return parse_one("interface_annotations", full, source, partial=True).annotations[0]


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
        "interest": a.interest, "sticky": a.sticky, "wan_circuit": a.is_wan_circuit,
        "not_wan_circuit": a.not_wan_circuit,
        "carrier": a.carrier, "carrier_circuit_id": a.carrier_circuit_id,
        "enterprise_circuit_id": a.enterprise_circuit_id, "circuit_type": a.circuit_type,
        "port_mbps": bps_to_mbps(a.port_bps), "down_mbps": bps_to_mbps(a.down_bps),
        "up_mbps": bps_to_mbps(a.up_bps), "capacity_override_bps": a.capacity_override_bps,
        "public_dashboard_eligible": a.public_dashboard, "display_rank": a.display_rank,
        "comment": iface.comment, "tags": list(tags),
    }  # fmt: skip


def merge_annotation(stored: Mapping[str, Any], changes: Mapping[str, Any]) -> dict[str, Any]:
    """Merge a change over the stored annotation; ``high_priority`` sets ``interest`` (META-011).

    ``true`` marks High priority. ``false`` moves a High priority interface to
    Primary and leaves any other as it is (E.42 #7). When a change names both
    keys, both stay, so the parser refuses them if they disagree.

    Args:
        stored: ``annotation_table`` of the interface.
        changes: The fields that change.

    Returns:
        dict[str, Any]: The table to parse.

    Raises:
        InventoryError: If the change removes the mark and sets High priority.
    """
    merged = over(stored, changes)
    high = changes.get("high_priority")
    if high and "interest" in changes and changes["interest"] is None:
        # The parser sees no key for a null, so it can't refuse this one.
        raise InventoryError("annotation", [Issue("high_priority", "contradicts interest = null")])
    if high is None:
        merged.pop("high_priority", None)
    elif isinstance(high, bool) and "interest" not in changes:
        if high or stored.get("interest") == InterestClass.HIGH:
            merged["interest"] = (InterestClass.HIGH if high else InterestClass.PRIMARY).value
        del merged["high_priority"]
    return merged


def edited(
    iface: Interface, tags: tuple[str, ...], changes: Mapping[str, Any]
) -> tuple[AnnotationEntry, InterfaceAnnotation]:
    """Lay a change over a stored interface, as an entry and as the annotation to store.

    What an edit can't set stays as it is stored: the site override, and the keys
    of a circuit in hirdir. One rate alone is refused only when the change names a
    rate (E.41 #12), so a stored one that hirdir decides never blocks other fields.

    Args:
        iface: The stored interface.
        tags: Its vakr tag names.
        changes: ``ANNOTATION_KEYS`` that change; ``None`` clears a field.

    Returns:
        tuple[AnnotationEntry, InterfaceAnnotation]: The checked entry and the annotation.

    Raises:
        InventoryError: Listing every problem by field.
    """
    have = iface.annotation
    entry = parse_annotation(merge_annotation(annotation_table(iface, tags), changes))
    if changes.keys() & RATE_FIELDS and (lone := lone_rate(entry.port_bps, entry.down_bps,
                                                           entry.up_bps)):  # fmt: skip
        raise InventoryError("annotation", [Issue(*lone)])
    if why := type_problem(entry, have):
        raise InventoryError("annotation", [Issue("circuit_type", why)])
    return entry, replace(
        wanted_annotation(entry), site_override=have.site_override,
        circuit_hid=have.circuit_hid, carrier_hid=have.carrier_hid,
    )  # fmt: skip
