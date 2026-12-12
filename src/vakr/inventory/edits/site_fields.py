"""A site edit as a ``[[sites]]`` table: its keys, its parser, and a stored site as a table.

Dependencies:
    vakr.inventory.edits.fields: The parser of one edit table.

Safety:
    Pure.

Example:
    >>> parse_site({"name": "dal1", "code": None}).code is None
    True
"""

from collections.abc import Mapping
from typing import Any

from vakr.domain.inventory import Site
from vakr.inventory.edits.fields import parse_one
from vakr.inventory.model import SiteEntry

SITE_KEYS = ("name", "code", "region", "time_zone", "description")
"""Site fields an edit may set: the ``[[sites]]`` keys but ``uuid`` (META-006)."""


def parse_site(table: Mapping[str, Any], source: str = "site") -> SiteEntry:
    """Parse a site table with the ``[[sites]]`` rules: the name rule, an IANA time zone.

    Args:
        table: The fields; ``None`` values are left out, so a blank code stays blank.
        source: Names the edit in messages.

    Returns:
        SiteEntry: The checked entry.

    Raises:
        InventoryError: Listing every problem by field.
    """
    return parse_one("sites", table, source).sites[0]


def site_table(site: Site, region: str | None) -> dict[str, Any]:
    """Write a stored site as the table that would declare it.

    Args:
        site: The site.
        region: The text that names its region, if any (E.41).

    Returns:
        dict[str, Any]: ``[[sites]]`` keys; unset fields are ``None``.

    Raises:
        None
    """
    return {"name": site.name, "code": site.code, "region": region,
            "time_zone": site.time_zone, "description": site.description}  # fmt: skip
