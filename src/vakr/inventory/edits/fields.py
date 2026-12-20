"""Edits in the terms of ``inventory.toml``: stored records as tables, parsed with the file's rules.

An edit is a mapping of the same keys a ``[[sites]]``, ``[[devices]]``, or
``[[interface_annotations]]`` table uses (``name``, ``address``,
``interval = "60s"``, ``wan_circuit``, ...). A change is merged over the
stored record written as such a table, and the whole table is parsed by
``vakr.inventory.parse``, so an edit obeys exactly the bounds, label rule,
address rule, and interval limits of the file (META-010, E.26). A value of
``None`` clears an optional field; an absent key keeps it.

Each kind of edit has a module of its own (``site_fields``,
``device_fields``, ``annotation_fields``); this one holds what they share.

Dependencies:
    vakr.inventory.parse, model: The parser and its records.

Safety:
    Pure. Problems name fields, never echo a comment.

Example:
    >>> parse_one("devices", {"name": "edge9", "address": "192.0.2.9"}, "x").devices[0].name
    'edge9'
"""

from collections.abc import Mapping
from typing import Any

from vakr.domain.hidden import typed_name
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import InventoryFile
from vakr.inventory.parse import parse_document
from vakr.inventory.parse_fields import Stored

_RENAMES = {"interval_s": "interval", "discovery_interval_s": "discovery_interval",
            "is_wan_circuit": "wan_circuit", "public_dashboard": "public_dashboard_eligible",
            "comment changed": "comment"}  # fmt: skip


def without_none(table: Mapping[str, Any]) -> dict[str, Any]:
    """Drop cleared fields, which a table expresses by leaving the key out.

    Args:
        table: Keys and values, ``None`` meaning "not set".

    Returns:
        dict[str, Any]: The table without ``None`` values.

    Raises:
        None
    """
    return {k: v for k, v in table.items() if v is not None}


def over(stored: Mapping[str, Any], changes: Mapping[str, Any]) -> dict[str, Any]:
    """Lay a change over a stored record's table.

    A stored name that the change keeps is marked ``Stored``, so only a name the change
    gives is judged for characters that can't be seen and look-alike spaces, and put in NFC
    form (E.41 #19, E.49 #32), as only a new name is for ``>`` (E.41 #6). Otherwise such a
    name, which hirdir may decide, would refuse every edit, or change in one that kept it.

    Args:
        stored: The record as a table.
        changes: The fields that change; ``None`` clears a field.

    Returns:
        dict[str, Any]: The table to parse.

    Raises:
        None
    """
    merged = dict(stored) | dict(changes)
    return {k: Stored(v) if isinstance(v, str) and v == stored.get(k) and typed_name(v) != (v, None)
            else v for k, v in merged.items()}  # fmt: skip


def _issues(exc: InventoryError, prefix: str) -> InventoryError:
    """Re-root the parser's paths (``devices[0].address``) at the edit's own fields.

    Args:
        exc: The parser's error.
        prefix: The table path to remove, such as ``devices[0].``.

    Returns:
        InventoryError: The same problems, with paths such as ``address``.

    Raises:
        None
    """
    found = [Issue(i.path.removeprefix(prefix), i.reason) for i in exc.issues]
    return InventoryError(exc.source, found)


def parse_one(
    key: str, table: Mapping[str, Any], source: str, *, partial: bool = False
) -> InventoryFile:
    """Parse one edit table as the only table of an inventory document.

    Args:
        key: The array it belongs to, such as ``sites``.
        table: The fields; ``None`` values are left out.
        source: Names the edit in messages.
        partial: The caller judges an annotation's rates with what the change names.

    Returns:
        InventoryFile: The document, whose ``key`` entries hold just this one.

    Raises:
        InventoryError: Listing every problem by field.
    """
    try:
        return parse_document({key: [without_none(table)]}, source, partial=partial)
    except InventoryError as exc:
        raise _issues(exc, f"{key}[0].") from None


def changed_field(detail: str) -> str:
    """Name the edit field of a change line such as ``interval_s: 60 -> 120``.

    Args:
        detail: One line of ``vakr.inventory.plan_model.diff``.

    Returns:
        str: The field as an edit names it, such as ``interval``.

    Raises:
        None
    """
    head = detail if detail == "comment changed" else detail.split(":", 1)[0]
    return _RENAMES.get(head, head)


def only_keys(changes: Mapping[str, Any], allowed: tuple[str, ...]) -> dict[str, Any]:
    """Refuse fields an edit may not set, such as a device's ``uuid``.

    Args:
        changes: The fields of the edit.
        allowed: ``SITE_KEYS``, ``DEVICE_KEYS``, or ``ANNOTATION_KEYS``.

    Returns:
        dict[str, Any]: The same fields.

    Raises:
        InventoryError: Naming every field that is not allowed.
    """
    bad = [Issue(k, f"not an editable field; expected one of: {', '.join(allowed)}")
           for k in changes if k not in allowed]  # fmt: skip
    if bad:
        raise InventoryError("edit", bad)
    return dict(changes)
