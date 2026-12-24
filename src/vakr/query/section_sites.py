"""The devices and the sites of a section: who stands for a site, and its circuits (E.61 #11, #13).

A graph for each site has room for one device. It is the first one in our order that has a
reading, so a site is not drawn by a device that nobody polls while another one answers.
The sites come in the order of their worst chosen device, and each says how many of its
devices are in trouble, so that a device that answers never hides one that is down.

Dependencies:
    vakr.domain: The section, and the bounds of its table.
    vakr.query.catalog_scope, interface_order, page_basis, page_devices, page_refs,
    section_views.

Safety:
    Bounded: at most ``MAX_NAMED`` devices, and ``MAX_SITE_CIRCUITS`` circuits for a site.

Example:
    >>> MAX_NAMED, NO_SITE
    (500, 'No site')
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from vakr.domain.dashboard_kinds import MAX_SITE_CIRCUITS, PerSite, SectionKind
from vakr.domain.dashboard_sections import Section
from vakr.domain.enums import StatusBucket
from vakr.domain.ids import InterfaceId, SiteId
from vakr.domain.interfaces import Interface
from vakr.logic.natural import natural_key
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_order import OK
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.catalog_views import InterfaceListRow
from vakr.query.interface_order import order_key
from vakr.query.page_basis import PageBasis
from vakr.query.page_devices import Selector
from vakr.query.page_refs import device_ref
from vakr.query.section_views import SelectionView, SiteGraphView, WorstDevice
from vakr.query.views import DeviceRow, Reading

MAX_NAMED = 500
"""Devices that a section names: one page of the device list (E.19, E.61)."""
NO_SITE = "No site"
type SiteCircuits = dict[SiteId | None, tuple[tuple[InterfaceListRow, ...], int]]


@dataclass(slots=True)
class SiteDevices:
    """The chosen devices of one site.

    Attributes:
        site_id: The site; ``None`` for the devices that have none.
        rows: The devices, the worst first.
    """

    site_id: SiteId | None
    rows: list[DeviceRow] = field(default_factory=list)

    @property
    def lead(self) -> DeviceRow:
        """The device that stands for the site.

        Args:
            None

        Returns:
            DeviceRow: The first in our order that has a reading, else the first of all.

        Raises:
            None
        """
        return min(self.rows, key=lambda row: (_without_reading(row), *our_order(row)))


def our_order(row: DeviceRow) -> tuple[Any, ...]:
    """Return the key of our order of a site's devices (E.60 #22): the smallest comes first.

    The key mark and the number of lane data stand before the name here, once a row has them.

    Args:
        row: The device's row.

    Returns:
        tuple[Any, ...]: Its name, in natural order.

    Raises:
        None
    """
    return (natural_key(row.name),)


def _without_reading(row: DeviceRow) -> int:
    """Say how little a device's ping tells now: the least comes first.

    Args:
        row: The device's row.

    Returns:
        int: 0 with a delay (E.60 #8), 1 with a loss alone, 2 when nothing fresh is known,
        as for a disabled device.

    Raises:
        None
    """
    for rank, reading in enumerate((row.latency, row.loss)):
        if reading.value is not None and not reading.stale:
            return rank
    return 2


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


def selection_of(
    basis: PageBasis, section: Section, selector: Selector, offset: int = 0
) -> SelectionView:
    """Say which devices a section covers, and name them for a plot.

    Args:
        basis: What the answer reads.
        section: The definition.
        selector: Its devices.
        offset: Devices to pass over, for the next page.

    Returns:
        SelectionView: The words, the counts, and at most ``MAX_NAMED`` devices.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    rows = selector.rows(basis.standing)
    if section.kind is not SectionKind.DEVICES:
        return SelectionView(selector.text, len(rows), 0, 0)
    drawn = rows
    if section.per_site is PerSite.ONE:
        drawn = [site.lead for site in by_site(basis.index, rows)]
    index = basis.index
    named = tuple(device_ref(index, index.devices[r.device_id])
                  for r in drawn[offset : offset + MAX_NAMED])  # fmt: skip
    more = max(len(drawn) - offset - len(named), 0)
    return SelectionView(selector.text, len(rows), len(drawn), more, named)


def sites_of(
    basis: PageBasis, section: Section, selector: Selector, offset: int = 0
) -> tuple[dict[str, Any], Reading]:
    """Work out a graph for each site.

    Args:
        basis: What the answer reads.
        section: The definition.
        selector: Its devices.
        offset: Sites to pass over, for the next page.

    Returns:
        tuple[dict[str, Any], Reading]: The sites with their counts, as fields of
        ``SectionView``, and the state of the telemetry.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    index = basis.index
    every = by_site(index, selector.rows(basis.standing))
    shown = every[offset : offset + (section.limit or 1)]
    leads = basis.finished([site.lead for site in shown])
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
            len(found.rows), sum(r.status.bucket is StatusBucket.ATTENTION for r in found.rows),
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
        lines.sort(key=lambda i: order_key(i, index.devices[i.device_id].name))
        first[key] = [i.id for i in lines[:MAX_SITE_CIRCUITS]]
    every = [i for ids in first.values() for i in ids]
    read = basis.catalog.pinned(every, basis.collector_id)
    rows = {e.interface_id: e.row for e in read.entries if e.row is not None}
    found = {key: (tuple(rows[i] for i in ids if i in rows), len(at[key]))
             for key, ids in first.items()}  # fmt: skip
    return found, read.telemetry
