"""Parse one ``[[devices]]`` table into a checked entry (11.3, 11.4, META-010).

With ``partial`` (an import) a device may leave out ``address``, since an
import row that omits a field keeps the stored value (E.38). CSV import
rows go through the same parser.

Dependencies:
    vakr.inventory.parse_fields: Field readers.

Safety:
    Pure: no I/O.

Example:
    >>> issues = []
    >>> parse_device({"name": "r1", "address": "192.0.2.1"}, "devices[0]", issues).address
    '192.0.2.1'
"""

from collections.abc import Collection

from vakr.domain.enums import AddressFamily, AdminState, ReachabilityStrategy
from vakr.domain.references import MAX_REFERENCE
from vakr.inventory import parse_fields as fields
from vakr.inventory.errors import Issue
from vakr.inventory.model import DeviceEntry
from vakr.policy.reader import TableReader

DEVICE_KEYS = frozenset({
    "name", "address", "site", "credential", "tags", "groups", "comment", "admin_state",
    "interval", "discovery_interval", "reachability", "address_family", "uuid",
    "collectors_off", "collectors_ping_only", "collectors_on",
})  # fmt: skip


def parse_device(
    table: object, at: str, issues: list[Issue], *, keys: Collection[str] | None = None,
    partial: bool = False,
) -> DeviceEntry | None:  # fmt: skip
    """Parse one ``[[devices]]`` table.

    Args:
        table: The table as loaded.
        at: Its location.
        issues: Problems are appended here.
        keys: Keys present, when the table omits empty values (a CSV row).
        partial: An import row, which may leave out ``address``.

    Returns:
        DeviceEntry | None: The entry, or ``None`` when it has problems.

    Raises:
        None
    """
    before, r = len(issues), TableReader(table, at, issues, DEVICE_KEYS)
    family = fields.enum_value(r, "address_family", AddressFamily)
    name = fields.name(r, "name", required=True)
    address = fields.address(r, family, required=not partial)
    entry = DeviceEntry(
        at, name or "", address or "",
        site=fields.name(r, "site", limit=MAX_REFERENCE, refers=True),
        credential=fields.name(r, "credential", refers=True), tags=fields.labels(r, "tags"),
        groups=fields.labels(r, "groups"), comment=fields.comment(r),
        admin_state=fields.enum_value(r, "admin_state", AdminState) or AdminState.ENABLED,
        interval_s=fields.seconds(r, "interval", "polling_interval"),
        discovery_interval_s=fields.seconds(r, "discovery_interval", "discovery_interval"),
        reachability=fields.enum_value(r, "reachability", ReachabilityStrategy),
        address_family=family, uuid=fields.uuid_value(r, "uuid"),
        collectors_off=fields.names(r, "collectors_off"),
        collectors_ping_only=fields.names(r, "collectors_ping_only"),
        collectors_on=fields.names(r, "collectors_on"),
        given=fields.given_fields(table, keys, DEVICE_KEYS),
    )  # fmt: skip
    return None if len(issues) > before else entry
