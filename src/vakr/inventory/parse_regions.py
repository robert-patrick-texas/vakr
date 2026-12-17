"""Parse one region table into a checked entry (META-014, E.41).

The keys are ``name``, ``code``, ``parent``, ``description`` and ``uuid``. The
parent is a reference to another region; what it names is checked where every
region is known.

Dependencies:
    vakr.inventory.parse_fields: Field readers.
    vakr.policy.reader: The typed table reader.

Safety:
    Pure: no I/O.

Example:
    >>> issues = []
    >>> parse_region({"name": "Central", "parent": "Americas"}, "regions[0]", issues).parent
    'Americas'
"""

from collections.abc import Collection

from vakr.domain.references import MAX_REFERENCE
from vakr.domain.regions import MAX_REGION_CODE
from vakr.inventory import parse_fields as fields
from vakr.inventory.errors import Issue
from vakr.inventory.model import RegionEntry
from vakr.policy.reader import TableReader

REGION_KEYS = frozenset({"name", "code", "parent", "description", "uuid"})


def parse_region(
    table: object, at: str, issues: list[Issue], *, keys: Collection[str] | None = None
) -> RegionEntry | None:
    """Parse one region table.

    Args:
        table: The table as loaded.
        at: Its location.
        issues: Problems are appended here.
        keys: Keys present, when the table omits empty values (a CSV row).

    Returns:
        RegionEntry | None: The entry, or ``None`` when it has problems.

    Raises:
        None
    """
    before, r = len(issues), TableReader(table, at, issues, REGION_KEYS)
    name = fields.name(r, "name", required=True)
    code = fields.name(r, "code", limit=MAX_REGION_CODE)
    parent = fields.name(r, "parent", limit=MAX_REFERENCE, refers=True)
    description, uuid = (r.text("description") or "").strip(), fields.uuid_value(r, "uuid")
    if name is None or len(issues) > before:
        return None
    given = fields.given_fields(table, keys, REGION_KEYS)
    return RegionEntry(at, name, code, parent, description, uuid, given)
