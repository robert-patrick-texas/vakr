"""The interfaces of a section: by a rule, or chosen one by one (ADR-041, E.61 #9, E.42 #4).

Rows come from ``CatalogQueries``, so a section says exactly what the interface lists say:
the same values, the same order, and no retired or Ignored interface.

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
from vakr.domain.ids import CollectorId
from vakr.domain.interfaces import Interface
from vakr.query.catalog_order import OK, InterfaceListRequest
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.interface_links import watched
from vakr.query.page_basis import PageBasis
from vakr.query.page_devices import Selector
from vakr.query.views import Reading

type Fields = dict[str, Any]
"""Some fields of ``SectionView``, by name."""


def rows_of(
    basis: PageBasis, chosen: Iterable[Interface], limit: int, collector: CollectorId | None
) -> tuple[Fields, Reading]:
    """Read the current values of the first of some interfaces, in the one order (E.49 #9).

    Args:
        basis: What the answer reads.
        chosen: The interfaces.
        limit: Most rows.
        collector: The position.

    Returns:
        tuple[Fields, Reading]: The rows with their counts, and the state of the telemetry.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    scope = InterfaceScope(interface_ids=frozenset(i.id for i in chosen))
    page = basis.catalog.interface_list(
        InterfaceListRequest(scope=scope, limit=limit, collector_id=collector)
    )
    more = page.total - len(page.rows)
    return {"interfaces": page.rows, "total": page.total, "more": more}, page.telemetry


def interfaces_of(
    basis: PageBasis, section: Section, selector: Selector, collector: CollectorId | None
) -> tuple[Fields, Reading]:
    """Work out the interfaces of a table, of graphs, or of stacked bands.

    Args:
        basis: What the answer reads.
        section: The definition.
        selector: Its devices; a page for any device takes its own device instead.
        collector: The position.

    Returns:
        tuple[Fields, Reading]: The rows with their counts, and the state of the telemetry.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    own = basis.about is PageAbout.DEVICE and section.kind is not SectionKind.BANDS
    if own and basis.device is None:  # the page is open for no device yet
        return {}, OK
    if section.interfaces:
        return _chosen(basis, section, collector)
    if basis.device is None:
        pool = selector.interfaces()
    else:
        pool = [i for i in basis.index.interfaces if i.device_id == basis.device.id]
    found = [i for i in pool if follows(section.which, i)]
    return rows_of(basis, found, section.limit or 1, collector)


def _chosen(
    basis: PageBasis, section: Section, collector: CollectorId | None
) -> tuple[Fields, Reading]:
    """Read the interfaces that a person chose one by one, in that order.

    Args:
        basis: What the answer reads.
        section: The definition.
        collector: The position.

    Returns:
        tuple[Fields, Reading]: As for ``interfaces_of``, with notes on what is left out.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    ids, notes = section.interfaces, []
    if basis.device is not None and section.kind is not SectionKind.BANDS:
        here = {i.id for i in basis.index.interfaces if i.device_id == basis.device.id}
        ids = tuple(i for i in section.interfaces if i in here)
        if away := len(section.interfaces) - len(ids):
            notes.append(f"{away} chosen on other devices, not shown")
    read = basis.catalog.pinned(ids, collector)
    rows = tuple(e.row for e in read.entries if e.row is not None)
    if gone := len(ids) - len(rows):
        notes.append(f"{gone} chosen that are retired or no longer exist, not shown")
    shown = rows[: section.limit]
    more = len(rows) - len(shown)
    found = {"interfaces": shown, "total": len(rows), "more": more, "notes": tuple(notes)}
    return found, read.telemetry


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
        case _:
            return True
