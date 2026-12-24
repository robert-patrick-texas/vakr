"""The sections of a custom page, each worked out for one answer (ADR-041, E.61 #13, MPOS-008).

A table's section carries its rows with current values. A section of graphs, and a plot,
carry what to read: devices, interfaces, sites and collectors. No history is read here:
a graph asks for its own when it comes into sight.

Dependencies:
    vakr.domain: The sections and their table.
    vakr.query.page_basis, section_interfaces, section_sites, section_views.

Safety:
    Read-only and bounded by the page's own limits (E.61). Two collectors are never merged:
    a section names those to draw, each one apart.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> from vakr.domain.dashboard_sections import make_section
    >>> from vakr.query.overview import OverviewQueries
    >>> basis = PageBasis(OverviewQueries(memory_uow_factory(), None), None, None)
    >>> section_view(basis, make_section(SectionKind.EVENTS, "Events"))[0].kind
    'events'
"""

from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.dashboard_kinds import SPECS, SectionKind
from vakr.domain.dashboard_sections import BOTH, Section
from vakr.domain.enums import InterestClass, StatusBucket
from vakr.query.catalog_order import OK
from vakr.query.overview_parts import summary
from vakr.query.page_basis import PageBasis
from vakr.query.page_devices import Selector
from vakr.query.section_interfaces import Fields, interfaces_of, rows_of
from vakr.query.section_sites import selection_of, site_ref, sites_of
from vakr.query.section_views import PageCollector, SectionView
from vakr.query.views import Reading

_ONE_POSITION = frozenset({SectionKind.INTERFACE_GRAPHS, SectionKind.BANDS})
"""Each collector counts the same traffic, so these show one position at a time (E.61 #12)."""


def section_view(basis: PageBasis, section: Section) -> tuple[SectionView, Reading]:
    """Work out one section.

    Args:
        basis: What the answer reads.
        section: The definition.

    Returns:
        tuple[SectionView, Reading]: The view, and the state of the telemetry it read.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    drawn, notes = drawn_collectors(basis, section)
    selector = Selector(basis.index, section.devices, basis.standing.kinds)
    found, telemetry = _found(basis, section, selector, drawn)
    has = SPECS[section.kind].has
    own = basis.about is PageAbout.DEVICE and "which" in has  # the page's device, no selection
    if "devices" in has and not own:
        found["selection"] = selection_of(basis, section, selector)
    found["notes"] = (*notes, *found.get("notes", ()))
    view = SectionView(
        kind=section.kind.value, title=section.title, look=section.look,
        width=section.width.value, height=section.height.value,
        collectors=tuple(c.collector_id for c in drawn),
        per_site=section.per_site.value if section.per_site else None,
        which=section.which.value if section.which else None, **found,
    )  # fmt: skip
    return view, telemetry


def _found(basis: PageBasis, section: Section, selector: Selector, drawn: list[PageCollector]
           ) -> tuple[Fields, Reading]:  # fmt: skip
    """Read what a section's kind shows.

    Args:
        basis: What the answer reads.
        section: The definition.
        selector: Its devices.
        drawn: The collectors to draw.

    Returns:
        tuple[Fields, Reading]: Fields of ``SectionView``, and the state of the telemetry.
        They are empty for a kind whose values the page reads from a standard page's routes.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    limit, position = section.limit or 1, basis.collector_id
    found: Fields = {}
    telemetry = OK
    match section.kind:
        case SectionKind.INTERFACE_GRAPHS | SectionKind.INTERFACE_TABLE | SectionKind.BANDS:
            shown = drawn[0].collector_id if drawn else position
            found, telemetry = interfaces_of(basis, section, selector, shown)
        case SectionKind.WAN_CIRCUITS:
            wan = [i for i in selector.interfaces() if i.on_wan_page]
            found, telemetry = rows_of(basis, wan, limit, position)
        case SectionKind.HIGH_PRIORITY:
            high = [i for i in selector.interfaces() if i.interest is InterestClass.HIGH]
            found, telemetry = rows_of(basis, high, limit, position)
        case SectionKind.ATTENTION:
            rows = [r for r in selector.rows(basis.standing)
                    if r.status.bucket is StatusBucket.ATTENTION]  # fmt: skip
            first = basis.standing.finish(rows[:limit])
            found = {"device_rows": first, "total": len(rows), "more": len(rows) - len(first)}
        case SectionKind.COUNTS:
            rows = selector.rows(basis.standing)
            found = {"summary": summary(rows, basis.standing.truncated), "total": len(rows)}
        case SectionKind.SITE_GRAPHS:
            found = sites_of(basis, section, selector)
        case SectionKind.SITE_FACTS:
            found = {"site": site_ref(basis.index, section.site_id)}
        case SectionKind.NOTE:
            found = {"text": section.text}
    return found, telemetry


def drawn_collectors(basis: PageBasis, section: Section) -> tuple[list[PageCollector], list[str]]:
    """Choose the collectors that a section draws (E.61 #12, MPOS-008).

    Args:
        basis: What the answer reads.
        section: The definition.

    Returns:
        tuple[list[PageCollector], list[str]]: The collectors, and a note when the chosen
        one gives no data and another one does.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    if section.collector is None:
        return [], []
    every = basis.collectors
    giving = [c for c in every if c.gives_data] or list(every)  # all silent: name them
    wanted, notes = section.collector.casefold(), []
    found = [c for c in giving if wanted in (BOTH, c.position.casefold())]
    if not found:
        found = giving
        if len(every) > 1:  # with one collector the choice means nothing
            notes.append(f"Collector {section.collector} gives no data")
    if section.kind in _ONE_POSITION:
        found = [c for c in found if c.collector_id == basis.collector_id][:1] or found[:1]
    return found, notes
