"""Read a bundle's regions, sites and operators (META-014, META-015, META-017, E.43).

Dependencies:
    re: The format's patterns for a code and a time zone.
    vakr.inventory.source.records, rows, values: The records and the field reads.

Safety:
    Pure. Text is bounded by the format; messages give the place, never a value.

Example:
    >>> from vakr.inventory.source.rows import Seen
    >>> row = Row({"operators": [{"id": "o1", "label": "Example Ops"}]}, "", Seen())
    >>> read_operators(row)[0].label
    'Example Ops'
"""

import re

from vakr.inventory.source.records import SourceOperator, SourceRegion, SourceSite
from vakr.inventory.source.rows import BundleError, Row
from vakr.inventory.source.values import MAX_ID, hid, reference, word

MAX_NAME = 200
"""Longest name in the format, which is inside vakr's own bound (E.41)."""
MAX_CODE = 40
"""Longest code of a region or a site, and longest label of an operator, in the format."""

COMMON = frozenset({"id", "hid", "origin", "external_ids", "updated_at", "record_status"})
"""Fields that every record of the format may have."""
REGION_FIELDS = COMMON | {"name", "code", "parent_id"}
SITE_FIELDS = COMMON | {"code", "name", "region_id", "latitude", "longitude", "time_zone"}
OPERATOR_FIELDS = COMMON | {"label"}

_CODE = re.compile(r"\S(.*\S)?")
_ZONE = re.compile(r"[A-Za-z][A-Za-z0-9_+-]*(/[A-Za-z0-9_+-]+)*")
_NO_ZONE = frozenset({"localtime", "posixrules", "Factory"})
"""Names in a host's zone folder that are no IANA zone."""


def read_regions(top: Row) -> tuple[SourceRegion, ...]:
    """Read the regions.

    Args:
        top: The bundle.

    Returns:
        tuple[SourceRegion, ...]: The regions, none of them inside itself.

    Raises:
        BundleError: At the first field that breaks the format.
    """
    found = []
    for row in top.rows("regions"):
        row.note_unknown(REGION_FIELDS)
        found.append(
            SourceRegion(
                id=row.required("id", MAX_ID),
                hid=hid(row),
                name=row.required("name", MAX_NAME),
                code=row.text("code", MAX_CODE),
                parent_id=reference(row, "parent_id", "regions"),
                record_status=word(row, "record_status"),
                given=row.given(frozenset({"code", "parent_id"})),
            )
        )
    _require_no_loop(found)
    return tuple(found)


def _require_no_loop(regions: list[SourceRegion]) -> None:
    """Refuse regions that are inside each other, which have no path.

    Args:
        regions: The regions.

    Returns:
        None

    Raises:
        BundleError: At a region from which the way up never ends.
    """
    parents = {region.id: region.parent_id for region in regions}
    ends: set[str | None] = {None}  # from each of these, the way up ends
    for i, region in enumerate(regions):
        way: set[str | None] = set()
        at: str | None = region.id
        while at not in ends:
            if at in way:
                raise BundleError(f"regions[{i}].parent_id", "is in a loop of regions")
            way.add(at)
            at = parents.get(at) if at is not None else None
        ends |= way


def read_sites(top: Row) -> tuple[SourceSite, ...]:
    """Read the sites.

    A time zone that this host doesn't know refuses nothing: hirdir's host may
    have a newer list of zones.

    Args:
        top: The bundle.

    Returns:
        tuple[SourceSite, ...]: The sites, each with a code of its own.

    Raises:
        BundleError: At the first field that breaks the format.
    """
    found, codes = [], set()
    for row in top.rows("sites"):
        row.note_unknown(SITE_FIELDS)
        code = row.required("code", MAX_CODE)
        if not _CODE.fullmatch(code):
            raise row.error("code", "must be on one line, with no space around it")
        if code.casefold() in codes:
            raise row.error("code", "is the code of an earlier site too")
        codes.add(code.casefold())
        if len(row.given(frozenset({"latitude", "longitude"}))) == 1:
            raise row.error("latitude", "and a longitude must come together")
        zone = row.text("time_zone", MAX_NAME, null=False, empty=False)
        if zone is not None and (zone in _NO_ZONE or not _ZONE.fullmatch(zone)):
            raise row.error("time_zone", "is not an IANA time zone")
        found.append(
            SourceSite(
                id=row.required("id", MAX_ID),
                hid=hid(row),
                name=row.required("name", MAX_NAME),
                code=code,
                region_id=reference(row, "region_id", "regions"),
                time_zone=zone,
                record_status=word(row, "record_status"),
                given=row.given(frozenset({"region_id", "time_zone"})),
            )
        )
    return tuple(found)


def read_operators(top: Row) -> tuple[SourceOperator, ...]:
    """Read the operators.

    Args:
        top: The bundle.

    Returns:
        tuple[SourceOperator, ...]: The operators.

    Raises:
        BundleError: At the first field that breaks the format.
    """
    found = []
    for row in top.rows("operators"):
        row.note_unknown(OPERATOR_FIELDS)
        label = row.required("label", MAX_CODE)
        found.append(SourceOperator(row.required("id", MAX_ID), hid(row), label))
    return tuple(found)
