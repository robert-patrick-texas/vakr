"""Parse one ``[[sites]]`` table into a checked entry (11.3, META-006).

The name rule, the code and region texts, and an IANA time zone. The
document parser and the edits' parser both end here, so a site obeys one
set of rules however it is entered.

Dependencies:
    vakr.inventory.parse_fields: Field readers.
    vakr.lifecycle.configmerge: ``known_zone``, the IANA zone check.

Safety:
    Pure: no I/O.

Example:
    >>> issues = []
    >>> parse_site({"name": "dal1"}, "sites[0]", issues).code, issues
    (None, [])
"""

from collections.abc import Collection

from vakr.domain.references import MAX_REFERENCE
from vakr.inventory import parse_fields as fields
from vakr.inventory.errors import Issue
from vakr.inventory.model import SiteEntry
from vakr.lifecycle.configmerge import known_zone
from vakr.policy.reader import TableReader

SITE_KEYS = frozenset({"name", "code", "region", "time_zone", "description", "uuid"})


def parse_site(
    table: object, at: str, issues: list[Issue], *, keys: Collection[str] | None = None
) -> SiteEntry | None:
    """Parse one ``[[sites]]`` table.

    Args:
        table: The table as loaded.
        at: Its location.
        issues: Problems are appended here.
        keys: Keys present, when the table omits empty values (a CSV row).

    Returns:
        SiteEntry | None: The entry, or ``None`` when it has problems.

    Raises:
        None
    """
    before, r = len(issues), TableReader(table, at, issues, SITE_KEYS)
    name, code = fields.name(r, "name", required=True), fields.name(r, "code")
    region = fields.name(r, "region", limit=MAX_REFERENCE, refers=True)
    zone = fields.name(r, "time_zone")
    if zone is not None and not known_zone(zone):  # never localtime, the host's own zone
        r.problem("time_zone", f"{zone!r} is not an IANA timezone")
    description, uuid = (r.text("description") or "").strip(), fields.uuid_value(r, "uuid")
    if name is None or len(issues) > before:
        return None
    given = fields.given_fields(table, keys, SITE_KEYS)
    return SiteEntry(at, name, code, region, zone, description, uuid, given)
