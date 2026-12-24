"""The interfaces of a section: by a rule, or chosen one by one (ADR-041, E.61 #9, E.42 #4).

Rows come from ``CatalogQueries``, so a section says exactly what the interface lists say:
the same values, the same order, and no retired interface. An Ignored one is listed by name
in a table that asks for it, and nowhere else (E.45 #18).

Dependencies:
    vakr.domain: The section and its rule.
    vakr.query.catalog_order, catalog_scope, interface_links, page_basis, page_devices.

Safety:
    Bounded by the section's ``limit``. Missing values stay missing, with a reason.

Example:
    >>> follows.__name__
    'follows'
"""

from collections.abc import Iterable
from typing import Any

from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.dashboard_kinds import SectionKind, Which
from vakr.domain.dashboard_sections import Section
from vakr.domain.enums import InterestClass
from vakr.domain.ids import CollectorId
from vakr.domain.interfaces import Interface
from vakr.query.catalog_order import OK, InterfaceListRequest
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.interface_links import watched
from vakr.query.interface_sorts import InterfaceSort
from vakr.query.page_basis import PageBasis
from vakr.query.page_devices import Selector
from vakr.query.views import Reading

type Fields = dict[str, Any]
"""Some fields of ``SectionView``, by name."""


FULLEST = InterfaceSort.ATTENTION_UTILIZATION
"""WAN circuits as their own page has them: down first, then the fullest (E.59 #8)."""
_NONE = {
    Which.WAN: "No WAN circuit",
    Which.WAN_STICKY: "No WAN or sticky interface",
    Which.WATCHED: "No High priority, Primary, WAN or sticky interface",
    Which.ALL: "No interface",
    Which.IGNORED: "No Ignored interface",
}
"""Why a section by a rule is empty; the place follows."""


def rows_of(
    basis: PageBasis, chosen: Iterable[Interface], limit: int, collector: CollectorId | None,
    offset: int = 0, sort: InterfaceSort = InterfaceSort.PRIORITY,
    interest: InterestClass | None = None,
) -> tuple[Fields, Reading]:  # fmt: skip
    """Read the current values of some interfaces.

    Args:
        basis: What the answer reads.
        chosen: The interfaces.
        limit: Most rows.
        collector: The position.
        offset: Rows to pass over, for the next page.
        sort: Their order; the one order of a device's page (E.49 #9) by default.
        interest: ``IGNORED`` lists the Ignored ones, which every other list leaves out.

    Returns:
        tuple[Fields, Reading]: The rows with their counts, and the state of the telemetry.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    scope = InterfaceScope(interface_ids=frozenset(i.id for i in chosen), interest=interest)
    request = InterfaceListRequest(scope=scope, sort=sort, offset=offset, limit=limit,
                                   collector_id=collector)  # fmt: skip
    page = basis.catalog.interface_list(request)
    more = max(page.total - offset - len(page.rows), 0)
    return {"interfaces": page.rows, "total": page.total, "more": more}, page.telemetry


def interfaces_of(
    basis: PageBasis, section: Section, selector: Selector, collector: CollectorId | None,
    offset: int = 0,
) -> tuple[Fields, Reading]:  # fmt: skip
    """Work out the interfaces of a table, of graphs, or of stacked bands.

    Args:
        basis: What the answer reads.
        section: The definition.
        selector: Its devices; a page for any device takes its own device instead.
        collector: The position.
        offset: Interfaces to pass over, for the next page.

    Returns:
        tuple[Fields, Reading]: The rows with their counts, and the state of the telemetry.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    own = basis.about is PageAbout.DEVICE and section.kind is not SectionKind.BANDS
    if own and basis.device is None:  # the page is open for no device yet
        return {}, OK
    if section.interfaces:
        return _chosen(basis, section, collector, offset)
    if basis.device is None:
        pool = selector.interfaces()
    else:
        pool = [i for i in basis.index.interfaces if i.device_id == basis.device.id]
    ignored = InterestClass.IGNORED if section.which is Which.IGNORED else None
    found = [i for i in pool if follows(section.which, i)]
    fields, telemetry = rows_of(basis, found, section.limit or 1, collector, offset,
                                interest=ignored)  # fmt: skip
    if not fields["total"] and section.which is not None:
        place = "on this device" if basis.device else "in this selection"
        fields["notes"] = (f"{_NONE[section.which]} {place}",)
    return fields, telemetry


def _chosen(
    basis: PageBasis, section: Section, collector: CollectorId | None, offset: int
) -> tuple[Fields, Reading]:
    """Read the interfaces that a person chose one by one, in that order.

    What is left out is counted in words: a band of four circuits that lacks one shows too
    small a sum, so a person must see it.

    Args:
        basis: What the answer reads.
        section: The definition.
        collector: The position.
        offset: Interfaces to pass over, for the next page.

    Returns:
        tuple[Fields, Reading]: As for ``interfaces_of``, with notes on what is left out.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    known = {i.id: i for i in basis.index.interfaces}
    own = basis.device.id if basis.device and section.kind is not SectionKind.BANDS else None
    away = [i for i in section.interfaces
            if own is not None and i in known and known[i].device_id != own]  # fmt: skip
    ignored = [i for i in section.interfaces if i not in away and i in known
               and known[i].interest is InterestClass.IGNORED]  # fmt: skip
    ids = [i for i in section.interfaces if i not in away and i not in ignored]
    read = basis.catalog.pinned(ids, collector)
    rows = tuple(e.row for e in read.entries if e.row is not None)
    left_out = ((len(away), "on other devices"),
                (len(ignored), "Ignored, so vakr does not poll them"),
                (len(ids) - len(rows), "retired, or no longer in vakr"))  # fmt: skip
    notes = tuple(f"{n} of the {len(section.interfaces)} chosen interfaces not shown: {why}"
                  for n, why in left_out if n)  # fmt: skip
    shown = rows[offset : offset + (section.limit or len(rows))]
    more = max(len(rows) - offset - len(shown), 0)
    return {"interfaces": shown, "total": len(rows), "more": more, "notes": notes}, read.telemetry


def follows(which: Which | None, iface: Interface) -> bool:
    """Tell whether an interface follows a section's rule.

    Args:
        which: The rule.
        iface: The interface.

    Returns:
        bool: True when it does; the interface list leaves out retired and Ignored ones.

    Raises:
        None
    """
    sticky = iface.annotation.sticky or iface.from_description.sticky
    match which:
        case Which.WAN:
            return iface.on_wan_page
        case Which.WAN_STICKY:
            return iface.on_wan_page or sticky
        case Which.WATCHED:
            return watched(iface)
        case Which.IGNORED:
            return iface.interest is InterestClass.IGNORED
        case _:
            return True
