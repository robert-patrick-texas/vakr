"""The sections of a custom page, each worked out for one answer (ADR-041, E.61 #13, MPOS-008).

A table's section carries its rows with current values. A section of graphs, and a plot,
carry what to read: devices, interfaces, sites and collectors. No history is read here:
a graph asks for its own when it comes into sight.

Dependencies:
    vakr.domain: The sections and their table.
    vakr.query.page_basis, page_refs, section_interfaces, section_sites, section_views.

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
from vakr.domain.dashboard_kinds import SPECS, SectionKind, Which
from vakr.domain.dashboard_sections import BOTH, Section
from vakr.domain.enums import AdminState, InterestClass
from vakr.domain.ids import CollectorId
from vakr.query.catalog_order import OK
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.delay_views import DelayCollector
from vakr.query.overview_parts import summary
from vakr.query.page_basis import PageBasis
from vakr.query.page_devices import Selector
from vakr.query.page_refs import site_ref
from vakr.query.section_interfaces import FULLEST, Fields, interfaces_of, rows_of
from vakr.query.section_sites import per_site_of, selection_of, sites_of
from vakr.query.section_views import SectionView
from vakr.query.site_boards import in_trouble
from vakr.query.views import Reading

_NO_TELEMETRY = frozenset({SectionKind.NOTE, SectionKind.BROWSE, SectionKind.SITE_FACTS})
"""What shows no measurement, so that a telemetry store in trouble says nothing of it."""
_ONE_POSITION = frozenset({SectionKind.INTERFACE_GRAPHS, SectionKind.BANDS, SectionKind.COMBINED,
                           SectionKind.GROUP_DELAY})  # fmt: skip
"""One position at a time: each collector counts the same traffic (E.61 #12), and a graph of a
group has a line for each device alone."""


def section_view(
    basis: PageBasis, section: Section, offset: int = 0
) -> tuple[SectionView, Reading]:
    """Work out one section.

    Args:
        basis: What the answer reads.
        section: The definition.
        offset: Rows, graphs, sites or devices to pass over, for the next page of the section.

    Returns:
        tuple[SectionView, Reading]: The view, and the state of the telemetry it read.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    drawn, notes = drawn_collectors(basis, section)
    selector = basis.selector(section.devices)
    asked = _asked(basis, section, drawn)
    found, telemetry = _found(basis, section, selector, drawn, asked, offset)
    spec = SPECS[section.kind]
    own = basis.about is PageAbout.DEVICE and (spec.one_device or "which" in spec.has)
    if own and basis.device is not None and basis.device.admin_state is AdminState.RETIRED:
        found["notes"] = ("This device is retired, so vakr does not poll it",)
    elif "devices" in spec.has and not own and section.which is not Which.CHOSEN:
        selection = selection_of(basis, section, selector, drawn, offset)
        found["selection"] = selection
        why = found.get("notes", ()) if selection.total else ()  # no device: no other reason
        found["notes"] = (*selector.notes(selection.total), *why)
    found["notes"] = (*notes, *found.get("notes", ()))
    per_site = per_site_of(section)
    view = SectionView(
        kind=section.kind.value, title=section.title, look=section.look,
        width=section.width.value, height=section.height.value,
        collectors=tuple(c.collector_id for c in drawn), collector_id=asked, offset=offset,
        per_site=per_site.value if per_site else None,
        which=section.which.value if section.which else None, **found,
    )  # fmt: skip
    return view, telemetry


def _asked(
    basis: PageBasis, section: Section, drawn: list[DelayCollector]
) -> CollectorId | None:  # fmt: skip
    """Say which one collector a section of traffic reads, if somebody chose one (E.87 #6).

    "Nobody chose" stays so: each interface is then read from the collector that reads its
    device. The collector of the page in its place would hide what only another one reads.

    Args:
        basis: What the answer reads.
        section: The definition.
        drawn: The collectors to draw.

    Returns:
        CollectorId | None: The one that the maker of the section or the reader of the page
        named, or that stands in for a collector of the page that gives no data.

    Raises:
        None
    """
    if not drawn:
        return basis.asked
    named = str(section.collector).casefold() == drawn[0].position.casefold()
    stands_in = section.kind in _ONE_POSITION and drawn[0].collector_id != basis.collector_id
    return drawn[0].collector_id if named or stands_in else basis.asked


def _found(basis: PageBasis, section: Section, selector: Selector, drawn: list[DelayCollector],
           asked: CollectorId | None, offset: int) -> tuple[Fields, Reading]:  # fmt: skip
    """Read what a section's kind shows.

    Args:
        basis: What the answer reads.
        section: The definition.
        selector: Its devices.
        drawn: The collectors to draw.
        asked: The one collector to read, if somebody chose one.
        offset: Items to pass over.

    Returns:
        tuple[Fields, Reading]: Fields of ``SectionView``, and the state of the telemetry.
        A kind whose values the page reads from a standard page's routes has no field, and
        still says when the telemetry can't be read (UI-014).

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    limit = section.limit or 1
    found: Fields = {}
    telemetry = OK if section.kind in _NO_TELEMETRY else basis.standing.health.telemetry
    match section.kind:
        case (SectionKind.INTERFACE_GRAPHS | SectionKind.INTERFACE_TABLE | SectionKind.BANDS
              | SectionKind.COMBINED):  # fmt: skip
            found, telemetry = interfaces_of(basis, section, selector, asked, offset)
        case SectionKind.WAN_CIRCUITS:
            wan = basis.ports.covered(InterfaceScope(wan_only=True), selector, in_order=False)
            found, telemetry = rows_of(basis, wan, limit, asked, offset, FULLEST)
        case SectionKind.HIGH_PRIORITY:
            high = basis.ports.covered(InterfaceScope(interest=InterestClass.HIGH), selector)
            found, telemetry = rows_of(basis, high, limit, asked, offset)
        case SectionKind.ATTENTION:
            rows = [r for r in selector.rows(basis.standing.rows)
                    if in_trouble(r)]  # fmt: skip
            first = basis.finished(rows[offset : offset + limit])
            more = max(len(rows) - offset - len(first), 0)
            found = {"device_rows": first, "total": len(rows), "more": more}
        case SectionKind.HEAD:
            own = [r for r in basis.standing.rows
                   if basis.device is not None and r.device_id == basis.device.id]  # fmt: skip
            found = {"device_rows": basis.finished(own)}
        case SectionKind.COUNTS:
            rows = selector.rows(basis.standing.rows)
            found = {"summary": summary(rows, basis.standing.truncated), "total": len(rows)}
        case SectionKind.SITE_GRAPHS:
            found, telemetry = sites_of(basis, section, selector, drawn, asked, offset)
        case SectionKind.SITE_FACTS:
            found = {"site": site_ref(basis.index, section.site_id)}
        case SectionKind.NOTE:
            found = {"text": section.text}
    return found, telemetry


def drawn_collectors(basis: PageBasis, section: Section) -> tuple[list[DelayCollector], list[str]]:
    """Choose the collectors that a section draws (E.61 #12, MPOS-008).

    Args:
        basis: What the answer reads.
        section: The definition.

    Returns:
        tuple[list[DelayCollector], list[str]]: The collectors, and a note when the chosen
        one gives no data and another one does.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    if section.collector is None:
        return [], []
    every = basis.standing.collectors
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
