"""Parse ``inventory.toml`` tables into checked entries (11.3, 11.4, META-010).

Each table is read through ``TableReader`` and the field readers in
``parse_fields``, so unknown keys, wrong types, and out-of-range values are
reported with their path, and every problem in the file is listed in one
run. Array lengths are bounded (E.26). Each kind of table has its parser in
a module of its own, because CSV import rows go through the same checks
(E.38).

Dependencies:
    vakr.policy.reader: Typed table reads that collect problems.
    vakr.inventory.parse_regions, parse_sites, parse_devices,
        parse_annotations: The parsers of one table.

Safety:
    Pure: no I/O. Values are data; nothing is executed or included.

Example:
    >>> doc = parse_document({"devices": [{"name": "r1", "address": "192.0.2.1"}]}, "x")
    >>> doc.devices[0].address, doc.devices[0].admin_state.value
    ('192.0.2.1', 'enabled')
"""

from collections.abc import Callable, Mapping
from typing import Any

from vakr.domain.regions import MAX_REGIONS
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import DeviceEntry, InventoryFile
from vakr.inventory.parse_annotations import parse_annotation
from vakr.inventory.parse_devices import parse_device
from vakr.inventory.parse_regions import parse_region
from vakr.inventory.parse_sites import parse_site
from vakr.policy.reader import TableReader

MAX_SITES = 1_000
MAX_DEVICES = 5_000
MAX_ANNOTATIONS = 20_000

_TOP = {"regions", "sites", "devices", "interface_annotations"}


def _entries[T](
    data: Mapping[str, Any], key: str, limit: int,
    parse: Callable[[object, str, list[Issue]], T | None], issues: list[Issue],
) -> tuple[T, ...]:  # fmt: skip
    """Parse one bounded array of tables.

    Args:
        data: The document.
        key: Array name.
        limit: Most entries allowed (E.26).
        parse: Parser for one table.
        issues: Problems are appended here.

    Returns:
        tuple[T, ...]: The valid entries, in file order.

    Raises:
        None
    """
    tables = data.get(key, [])
    if not isinstance(tables, list):
        issues.append(Issue(key, "expected an array of tables, such as [[" + key + "]]"))
        return ()
    if len(tables) > limit:
        issues.append(Issue(key, f"at most {limit} entries are allowed (E.26)"))
        return ()
    return tuple(e for i, t in enumerate(tables) if (e := parse(t, f"{key}[{i}]", issues)))


def parse_document(data: Mapping[str, Any], source: str, *, partial: bool = False) -> InventoryFile:
    """Check a loaded ``inventory.toml`` document, table by table.

    Args:
        data: The top-level table from ``tomllib``.
        source: File name for messages.
        partial: A TOML import (E.38), whose devices may leave out ``address``.

    Returns:
        InventoryFile: Every entry, in file order.

    Raises:
        InventoryError: Listing every problem with its path.
    """
    issues: list[Issue] = []
    TableReader(data, "", issues, _TOP)

    def device(table: object, at: str, found: list[Issue]) -> DeviceEntry | None:
        """Parse a device table in this document's mode.

        Args:
            table: The table.
            at: Its location.
            found: Problems are appended here.

        Returns:
            DeviceEntry | None: The entry.

        Raises:
            None
        """
        return parse_device(table, at, found, partial=partial)

    regions = _entries(data, "regions", MAX_REGIONS, parse_region, issues)
    sites = _entries(data, "sites", MAX_SITES, parse_site, issues)
    devices = _entries(data, "devices", MAX_DEVICES, device, issues)
    notes = _entries(data, "interface_annotations", MAX_ANNOTATIONS, parse_annotation, issues)
    if issues:
        raise InventoryError(source, issues)
    return InventoryFile(source, sites, devices, notes, regions)
