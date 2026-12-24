"""The devices and the sites of a section: who stands for a site, and its circuits (E.61 #11, #13).

Dependencies:
    vakr.domain: The section, and the bounds of its table.
    vakr.query.catalog_scope, interface_order, page_basis, page_devices, section_views.

Safety:
    Bounded: at most ``MAX_NAMED`` devices, and ``MAX_SITE_CIRCUITS`` circuits for a site.

Example:
    >>> MAX_NAMED, NO_SITE
    (500, 'No site')
"""

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from vakr.domain.dashboard_kinds import MAX_SITE_CIRCUITS, PerSite, SectionKind
from vakr.domain.dashboard_sections import Section
from vakr.domain.enums import AdminState
from vakr.domain.ids import InterfaceId, SiteId
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device
from vakr.logic.natural import natural_key
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.catalog_views import InterfaceListRow
from vakr.query.interface_order import order_key
from vakr.query.page_basis import PageBasis
from vakr.query.page_devices import Selector
from vakr.query.section_views import DeviceRef, SelectionView, SiteGraphView, SiteRef
from vakr.query.views import DeviceRow

MAX_NAMED = 500
"""Devices that a section names: one page of the device list (E.19, E.61)."""
NO_SITE = "No site"
type SiteCircuits = dict[SiteId | None, tuple[tuple[InterfaceListRow, ...], int]]


def device_ref(index: CatalogIndex, device: Device) -> DeviceRef:
    """Name one device with its site.

    Args:
        index: The inventory.
        device: The device.

    Returns:
        DeviceRef: The name.

    Raises:
        None
    """
    site = index.sites.get(device.site_id) if device.site_id else None
    label = index.site_label(site) if site else None
    return DeviceRef(device.id, device.name, device.site_id, label)


def beside(index: CatalogIndex, device: Device | None
           ) -> tuple[DeviceRef | None, DeviceRef | None]:  # fmt: skip
    """Name the device before one and the device after it, in the order of their names (E.61 #14).

    Args:
        index: The inventory.
        device: The device; ``None`` when a page is open for none yet.

    Returns:
        tuple[DeviceRef | None, DeviceRef | None]: The two; retired devices are left out.
        Without a device there is none before it, and the first device comes next.

    Raises:
        None
    """
    live = [d for d in index.devices.values() if d.admin_state is not AdminState.RETIRED]
    if device is None:
        first = min(live, key=_name_order, default=None)
        return None, device_ref(index, first) if first else None
    here = _name_order(device)
    before = max((d for d in live if _name_order(d) < here), key=_name_order, default=None)
    after = min((d for d in live if _name_order(d) > here), key=_name_order, default=None)
    return (device_ref(index, before) if before else None,
            device_ref(index, after) if after else None)  # fmt: skip


def _name_order(device: Device) -> tuple[Any, ...]:
    """Return the key of the natural order of names.

    Args:
        device: The device.

    Returns:
        tuple[Any, ...]: Smaller sorts first; no two devices have the same key.

    Raises:
        None
    """
    return natural_key(device.name), str(device.id)


def site_ref(index: CatalogIndex, site_id: SiteId | None) -> SiteRef | None:
    """Name the site of a ``site_facts`` section.

    Args:
        index: The inventory.
        site_id: The site.

    Returns:
        SiteRef | None: The site; its name is ``None`` when vakr no longer has it.

    Raises:
        None
    """
    if site_id is None:
        return None
    site = index.sites.get(site_id)
    return SiteRef(site_id, index.site_label(site) if site else None)


def stands_first(row: DeviceRow) -> tuple[Any, ...]:
    """Return the key by which one device stands for its site: the smallest one does.

    Args:
        row: The device's row.

    Returns:
        tuple[Any, ...]: Its name, in natural order.

    Raises:
        None
    """
    return natural_key(row.name)


def one_each(index: CatalogIndex, rows: Iterable[DeviceRow]
             ) -> list[tuple[SiteId | None, DeviceRow]]:  # fmt: skip
    """Choose the device that stands for each site.

    Args:
        index: The inventory.
        rows: Devices, the worst first.

    Returns:
        list[tuple[SiteId | None, DeviceRow]]: Each site with its device, the site whose
        device is worst first.

    Raises:
        None
    """
    lead: dict[SiteId | None, tuple[int, DeviceRow]] = {}
    for n, row in enumerate(rows):
        site_id = index.devices[row.device_id].site_id
        if site_id not in lead or stands_first(row) < stands_first(lead[site_id][1]):
            lead[site_id] = (n, row)
    worst_first = sorted(lead.items(), key=lambda item: item[1][0])
    return [(site_id, row) for site_id, (_, row) in worst_first]


def selection_of(basis: PageBasis, section: Section, selector: Selector) -> SelectionView:
    """Say which devices a section covers, and name them for a plot.

    Args:
        basis: What the answer reads.
        section: The definition.
        selector: Its devices.

    Returns:
        SelectionView: The words, the count, and at most ``MAX_NAMED`` devices.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    rows = selector.rows(basis.standing)
    if section.kind is not SectionKind.DEVICES:
        return SelectionView(selector.text, len(rows), 0)
    if section.per_site is PerSite.ONE:
        rows = [row for _, row in one_each(basis.index, rows)]
    index = basis.index
    named = tuple(device_ref(index, index.devices[r.device_id]) for r in rows[:MAX_NAMED])
    return SelectionView(selector.text, len(rows), len(rows) - len(named), named)


def sites_of(basis: PageBasis, section: Section, selector: Selector) -> dict[str, Any]:
    """Work out a graph for each site.

    Args:
        basis: What the answer reads.
        section: The definition.
        selector: Its devices.

    Returns:
        dict[str, Any]: Fields of ``SectionView``: the sites with their counts.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    index = basis.index
    leads = one_each(index, selector.rows(basis.standing))
    shown = leads[: section.limit]
    rows = basis.standing.finish([row for _, row in shown])
    circuits = _circuits(basis, {s for s, _ in shown}) if section.look == "ping_wan" else {}
    sites = []
    for (site_id, _), row in zip(shown, rows, strict=True):
        site = index.sites.get(site_id) if site_id else None
        lines, total = circuits.get(site_id, ((), 0))
        name = index.site_label(site) if site else NO_SITE
        sites.append(SiteGraphView(site_id, name, row, lines, total))
    return {"sites": tuple(sites), "total": len(leads), "more": len(leads) - len(shown)}


def _circuits(basis: PageBasis, wanted: set[SiteId | None]) -> SiteCircuits:
    """Read the first WAN circuits of some sites, whatever device they are on.

    Args:
        basis: What the answer reads.
        wanted: The sites.

    Returns:
        SiteCircuits: For each site, its first rows, and how many circuits it has.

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
    return {key: (tuple(rows[i] for i in ids if i in rows), len(at[key]))
            for key, ids in first.items()}  # fmt: skip
