"""Region edits in the terms of a ``[[regions]]`` table (META-014, META-010).

Dependencies:
    vakr.inventory.parse_regions: The table's rules.
    vakr.inventory.edits.fields: What a cleared field means.

Safety:
    Pure. Problems name fields, never echo a description.

Example:
    >>> parse_region_edit({"name": "EMEA", "code": None}).code is None
    True
"""

from collections.abc import Mapping
from typing import Any

from vakr.domain.regions import Region
from vakr.inventory.edits.fields import without_none
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import RegionEntry
from vakr.inventory.parse_regions import parse_region

REGION_KEYS = ("name", "code", "parent", "description")
"""Region fields an edit may set: the ``[[regions]]`` keys but ``uuid``."""


def parse_region_edit(table: Mapping[str, Any]) -> RegionEntry:
    """Parse a region table with the ``[[regions]]`` rules.

    Args:
        table: The fields; ``None`` values are left out.

    Returns:
        RegionEntry: The checked entry.

    Raises:
        InventoryError: Listing every problem by field.
    """
    issues: list[Issue] = []
    entry = parse_region(without_none(table), "", issues)
    if entry is None:
        raise InventoryError("region", [Issue(i.path.lstrip("."), i.reason) for i in issues])
    return entry


def region_table(region: Region, parent: str | None) -> dict[str, Any]:
    """Write a stored region as the table that would declare it.

    Args:
        region: The region.
        parent: The text that names its parent, if any.

    Returns:
        dict[str, Any]: ``REGION_KEYS``; unset fields are ``None``.

    Raises:
        None
    """
    return {"name": region.name, "code": region.code, "parent": parent,
            "description": region.description}  # fmt: skip
