"""The devices and the sites of a section: who stands for a site, and its circuits (E.61 #11, #13).

A graph for each site has room for one device, and a plot may show one or four of a site. The
rule is that of the latency answer (E.60 #8): the first in our order that has a delay now.
The sites come in the order of their worst chosen device, and each says how many of its
devices are in trouble, so that a device that answers never hides one that is down.

A plot of latency names the devices that stand out first, by the median of their last three
polls (E.60 #3). So a page that draws only those asks ``/latency`` for the first few.

Dependencies:
    vakr.domain: The section, and the bounds of its table.
    vakr.query.delay_order, delays, standing: Latency against usual, from one judgement.
    vakr.query.catalog_scope, interface_sorts, page_basis, page_devices, page_refs,
    section_views, site_boards.

Safety:
    Bounded: at most ``MAX_NAMED`` devices, and ``MAX_SITE_CIRCUITS`` circuits for a site.

Example:
    >>> MAX_NAMED, sorted(PLACES)
    (500, ['squares', 'strips'])
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from vakr.domain.dashboard_kinds import MAX_SITE_CIRCUITS, PerSite, SectionKind
from vakr.domain.dashboard_sections import Section
from vakr.domain.ids import CollectorId, DeviceId, InterfaceId, SiteId
from vakr.domain.interfaces import Interface
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_order import OK
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.catalog_views import InterfaceListRow
from vakr.query.delay_counts import counts, seen_alone
from vakr.query.delay_order import SORTS, stand_for
from vakr.query.delay_views import CollectorCounts, DelayCollector, DelayRow, DelaySort
from vakr.query.interface_sorts import priority_key
from vakr.query.page_basis import PageBasis
from vakr.query.page_devices import Selector
from vakr.query.page_refs import device_ref
from vakr.query.section_views import DeviceRef, SelectionView, SiteGraphView, WorstDevice
from vakr.query.site_boards import NO_SITE, in_trouble
from vakr.query.views import DeviceRow, Reading

MAX_NAMED = 500
"""Devices that a section names: one page of the device list (E.19, E.61)."""
PLACES = frozenset({"squares", "strips"})
"""The plots that show states and no latency, so the worst state comes first."""
type SiteCircuits = dict[SiteId | None, tuple[tuple[InterfaceListRow, ...], int]]
type Delays = Mapping[DeviceId, DelayRow]


@dataclass(slots=True)
class SiteDevices:
    """The chosen devices of one site.

    Attributes:
        site_id: The site; ``None`` for the devices that have none.
        rows: The devices, the worst first.
    """

    site_id: SiteId | None
    rows: list[DeviceRow] = field(default_factory=list)

    def standing(self, per_site: PerSite, delays: Delays) -> list[DeviceRow]:
        """Return the devices that stand for the site, by the one rule (E.60 #8).

        Args:
            per_site: One, the best and the worst two, or all.
            delays: The latency of each device.

        Returns:
            list[DeviceRow]: The devices, the worst first.

        Raises:
            None
        """
        chosen = {r.device_id for r in stand_for([delays[r.device_id] for r in self.rows],
                                                 per_site)}  # fmt: skip
        return [row for row in self.rows if row.device_id in chosen]


def by_site(index: CatalogIndex, rows: Iterable[DeviceRow]) -> list[SiteDevices]:
    """Group devices by their site.

    Args:
        index: The inventory.
        rows: Devices, the worst first.

    Returns:
        list[SiteDevices]: The sites, the one with the worst device first.

    Raises:
        None
    """
    found: dict[SiteId | None, SiteDevices] = {}  # keeps the order in which sites come
    for row in rows:
        site_id = index.devices[row.device_id].site_id
        found.setdefault(site_id, SiteDevices(site_id)).rows.append(row)
    return list(found.values())


def seen_by(basis: PageBasis, drawn: Sequence[DelayCollector]) -> Delays:
    """Return the latency that a section goes by: what the collectors that it draws see.

    Args:
        basis: What the answer reads.
        drawn: The collectors to draw.

    Returns:
        Delays: One collector's view while the section draws one of several, else all.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    alone = len(drawn) == 1 < len(basis.standing.collectors)
    only: CollectorId | None = drawn[0].collector_id if alone else None
    return basis.standing.delays(only)


def counted(basis: PageBasis, rows: Sequence[DeviceRow]) -> tuple[CollectorCounts, ...]:
    """Count what all collectors see of some devices, and what each one sees (E.63 #14).

    Args:
        basis: What the answer reads.
        rows: The devices.

    Returns:
        tuple[CollectorCounts, ...]: All together first; nothing with fewer than two that give data.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    giving = [c.collector_id for c in basis.standing.collectors if c.gives_data]
    if len(giving) < 2:
        return ()
    every = basis.standing.delays()
    seen = [every[r.device_id] for r in rows]
    return (CollectorCounts(None, counts(seen)),
            *(CollectorCounts(c, counts(seen_alone(seen, c))) for c in giving))  # fmt: skip


def _named(index: CatalogIndex, row: DeviceRow, look: str) -> DeviceRef:
    """Name a device for a plot, with what its drawing needs beside the latency.

    Args:
        index: The inventory.
        row: The device's row.
        look: The drawing.

    Returns:
        DeviceRef: Its name; its state for ``squares`` and ``strips``; since when, its kind
        and the parts of its site's name for ``strips``.

    Raises:
        None
    """
    ref = device_ref(index, index.devices[row.device_id])
    if look not in PLACES:
        return ref
    if look != "strips":
        return replace(ref, status=row.status)
    site = index.sites.get(ref.site_id) if ref.site_id else None
    region = index.region_of(site)
    return replace(ref, status=row.status, status_since=row.status_since, kind=row.kind,
                   site_name=site.name if site else None,
                   region=region.path if region else None)  # fmt: skip


def selection_of(
    basis: PageBasis, section: Section, selector: Selector, drawn: Sequence[DelayCollector],
    offset: int = 0,
) -> SelectionView:  # fmt: skip
    """Say which devices a section covers, and name them for a plot.

    Args:
        basis: What the answer reads.
        section: The definition.
        selector: Its devices.
        drawn: The collectors to draw.
        offset: Devices to pass over, for the next page.

    Returns:
        SelectionView: The words, the counts, and at most ``MAX_NAMED`` devices.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    rows = selector.rows(basis.standing.rows)
    if section.kind is not SectionKind.DEVICES:
        names = section.kind is SectionKind.ATTENTION and section.look == "names"
        return SelectionView(selector.text, len(rows), 0, 0, terms=selector.words,
                             board=basis.standing.board(rows) if names else ())  # fmt: skip
    per_site, shown, latency = section.per_site or PerSite.ALL, rows, None
    each: tuple[CollectorCounts, ...] = ()
    if section.look not in PLACES or per_site is not PerSite.ALL:
        delays = seen_by(basis, drawn)
        latency = counts([delays[r.device_id] for r in rows])
        each = counted(basis, rows)
        if per_site is PerSite.ALL:
            unusual = SORTS[DelaySort.UNUSUAL]
            shown = sorted(rows, key=lambda r: unusual(delays[r.device_id]))
        else:
            sites = by_site(basis.index, rows)
            shown = [row for site in sites for row in site.standing(per_site, delays)]
    page = shown[offset : offset + MAX_NAMED]
    if section.look == "strips":
        page = basis.finished(page)
    named = tuple(_named(basis.index, r, section.look) for r in page)
    more = max(len(shown) - offset - len(named), 0)
    board = basis.standing.board(shown) if section.look == "squares" else ()
    return SelectionView(
        selector.text, len(rows), len(shown), more, named, latency, selector.words, each, board
    )


def sites_of(
    basis: PageBasis, section: Section, selector: Selector, drawn: Sequence[DelayCollector],
    offset: int = 0,
) -> tuple[dict[str, Any], Reading]:  # fmt: skip
    """Work out a graph for each site.

    Args:
        basis: What the answer reads.
        section: The definition.
        selector: Its devices.
        drawn: The collectors to draw.
        offset: Sites to pass over, for the next page.

    Returns:
        tuple[dict[str, Any], Reading]: The sites with their counts, as fields of
        ``SectionView``, and the state of the telemetry.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    index, delays = basis.index, seen_by(basis, drawn)
    every = by_site(index, selector.rows(basis.standing.rows))
    shown = every[offset : offset + (section.limit or 1)]
    leads = basis.finished([site.standing(PerSite.ONE, delays)[0] for site in shown])
    circuits, telemetry = {}, basis.standing.health.telemetry
    if section.look == "ping_wan":
        circuits, read = _circuits(basis, {site.site_id for site in shown})
        telemetry = read if read.value != OK.value else telemetry
    sites = []
    for found, lead in zip(shown, leads, strict=True):
        site = index.sites.get(found.site_id) if found.site_id else None
        lines, total = circuits.get(found.site_id, ((), 0))
        worst = found.rows[0]
        sites.append(SiteGraphView(
            found.site_id, index.site_label(site) if site else NO_SITE, lead, lines, total,
            len(found.rows), sum(map(in_trouble, found.rows)),
            WorstDevice(device_ref(index, index.devices[worst.device_id]), worst.status),
        ))  # fmt: skip
    more = max(len(every) - offset - len(shown), 0)
    return {"sites": tuple(sites), "total": len(every), "more": more}, telemetry


def _circuits(basis: PageBasis, wanted: set[SiteId | None]) -> tuple[SiteCircuits, Reading]:
    """Read the first WAN circuits of some sites, whatever device they are on.

    Args:
        basis: What the answer reads.
        wanted: The sites.

    Returns:
        tuple[SiteCircuits, Reading]: For each site, its first rows and how many circuits it
        has, and the state of the telemetry.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    index = basis.index
    at: dict[SiteId | None, list[Interface]] = defaultdict(list)
    for iface in InterfaceScope(wan_only=True).select(index):
        site = index.site_of(iface)
        if (key := site.id if site else None) in wanted:
            at[key].append(iface)
    first: dict[SiteId | None, list[InterfaceId]] = {}
    for key, lines in at.items():
        lines.sort(key=lambda i: priority_key(index, i))
        first[key] = [i.id for i in lines[:MAX_SITE_CIRCUITS]]
    every = [i for ids in first.values() for i in ids]
    read = basis.catalog.pinned(every, basis.collector_id)
    rows = {e.interface_id: e.row for e in read.entries if e.row is not None}
    found = {key: (tuple(rows[i] for i in ids if i in rows), len(at[key]))
             for key, ids in first.items()}  # fmt: skip
    return found, read.telemetry
