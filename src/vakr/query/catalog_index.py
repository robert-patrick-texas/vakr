"""A bounded in-memory index of the inventory, reused until metadata changes (12.1, 12.9).

Search, the interface list, rankings and the overview all need the whole inventory: names
to match, sites, regions and carriers to group by, annotations to filter on. ``IndexCache``
keeps the last index: the store's stamp tells when it is out of date, and then only the
interfaces that changed are decoded again (E.61 #22). All that judges devices takes its
inventory from the same copy (``IndexCache.inventory``). Collectors and our order are not
in the stamp, so they are always reread; there are few. Reads stop at the bounds of E.29
and say so with ``truncated``.

A region filter means the sites in that region and in every region inside it
(META-014). ``sites_at`` works those sites out once for each request.

Share one cache in each process; it is thread-safe.
Dependencies:
    vakr.ports.metadata: Repositories, the stamp, and what changed.
    vakr.query.snapshot, settings: The inventory record, bounded paging, and limits.

Safety:
    Read-only. Records carry credential *names* only; views built from the
    index never expose them (TUI-010).

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> IndexCache(memory_uow_factory()).get().interfaces
    ()
"""

import threading
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from vakr.domain.catalog import Collector, Group, Tag
from vakr.domain.enums import AdminState
from vakr.domain.errors import NotFoundError
from vakr.domain.ids import DeviceId, GroupId, InterfaceId, RegionId, SiteId, TagId
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device, Site
from vakr.domain.paging import MAX_PAGE_LIMIT
from vakr.domain.region_tree import RegionRef, RegionTree
from vakr.logic.natural import natural_key
from vakr.ports.metadata import (
    DeviceFilter,
    InventoryStamp,
    MetadataUnitOfWork,
    MetadataUnitOfWorkFactory,
)
from vakr.query.settings import QuerySettings
from vakr.query.snapshot import Inventory, pages


@dataclass(frozen=True, slots=True)
class CatalogIndex:
    """Every inventory record a list, search, or ranking needs.

    Attributes:
        devices: Devices by ID, retired included.
        interfaces: Interfaces in repository order, retired included.
        sites: Sites by ID, in repository order, retired included.
        regions: Every region, in repository order, retired included.
        tags: Tags by ID.
        groups: Groups by ID.
        collectors: Collectors in natural position order.
        truncated: True when more devices, interfaces, sites or regions exist than were read.
        stamp: What the store said of the inventory when the index was read.
        devices_cut: True when more devices exist than were read, so that the device list
            must read those that it wants itself.
        counts: ``(active, total)`` interfaces of each device, retired ones left out.
        counts_cut: True when interfaces were too many to count.
        last_changes: Each device's newest lifecycle transition (TUI-002).
        order: The place of each interface in the one order (E.49 #9), worked out when a
            list first asks. It lives as long as the inventory does not change.
    """

    devices: dict[DeviceId, Device]
    interfaces: tuple[Interface, ...]
    sites: dict[SiteId, Site]
    regions: RegionTree
    tags: dict[TagId, Tag]
    groups: dict[GroupId, Group]
    collectors: tuple[Collector, ...]
    truncated: bool
    stamp: InventoryStamp
    devices_cut: bool = False
    counts: dict[DeviceId, tuple[int, int]] = field(default_factory=dict)
    counts_cut: bool = False
    last_changes: dict[DeviceId, datetime] = field(default_factory=dict)
    order: dict[InterfaceId, Any] = field(default_factory=dict, compare=False, repr=False)

    def site_of(self, interface: Interface) -> Site | None:
        """Return an interface's site: its override, else its device's.

        Args:
            interface: The interface.

        Returns:
            Site | None: The site, if any.

        Raises:
            None
        """
        override = interface.annotation.site_override
        if override is not None:
            return self.sites.get(override)
        device = self.devices.get(interface.device_id)
        return self.sites.get(device.site_id) if device and device.site_id else None

    def region_of(self, site: Site | None) -> RegionRef | None:
        """Return the region a site is directly in.

        Args:
            site: The site, if any.

        Returns:
            RegionRef | None: The region with its path, if any.

        Raises:
            None
        """
        return self.regions.ref(site.region_id) if site else None

    def site_label(self, site: Site) -> str:
        """Name a site in one text that no other site shares (META-015).

        Args:
            site: The site.

        Returns:
            str: Such as ``Dallas (Americas > Central)``; the name alone in no region.

        Raises:
            None
        """
        region = self.region_of(site)
        return f"{site.name} ({region.path})" if region else site.name

    def sites_at(
        self, site_id: SiteId | None, region_id: RegionId | None
    ) -> frozenset[SiteId] | None:
        """Return the sites that a site filter and a region filter leave (META-014, E.28 #13).

        Args:
            site_id: Only this site.
            region_id: Only sites in this region or in a region inside it.

        Returns:
            frozenset[SiteId] | None: The sites, none for an unknown region; ``None``
            when neither filter is given.

        Raises:
            None
        """
        if region_id is None:
            return None if site_id is None else frozenset((site_id,))
        try:
            inside = self.regions.inside(region_id)
        except NotFoundError:
            return frozenset()
        return frozenset(s.id for s in self.sites.values()
                         if s.region_id in inside and site_id in (None, s.id))  # fmt: skip


def read_collectors(uow: MetadataUnitOfWork) -> tuple[Collector, ...]:
    """Read every collector in natural position order.

    Args:
        uow: An open unit of work.

    Returns:
        tuple[Collector, ...]: The collectors.

    Raises:
        StorageError: If the store cannot be read.
    """
    found, _ = pages(uow.collectors.list_page, MAX_PAGE_LIMIT)
    return tuple(sorted(found, key=lambda c: (natural_key(c.position), c.name, str(c.id))))


def read_index(uow: MetadataUnitOfWork, settings: QuerySettings,
               held: CatalogIndex | None = None) -> CatalogIndex:  # fmt: skip
    """Read the bounded index in one unit of work.

    Args:
        uow: An open unit of work; nothing is written.
        settings: Read bounds (E.29).
        held: The last index: an interface of it that did not change is not decoded again.

    Returns:
        CatalogIndex: The index.

    Raises:
        StorageError: If the store cannot be read.
    """
    limits, copy = settings.limits, uow.inventory_copy
    stamp, known = copy.stamp(), ()
    if held is not None and held.stamp.replaced == stamp.replaced:
        known = held.interfaces
    devices, more_devices = pages(
        lambda p: uow.devices.list_page(p, DeviceFilter(include_retired=True)), limits.max_devices
    )
    interfaces, more_interfaces = copy.interfaces(known, limits.max_interfaces_counted)
    counts, counts_cut = copy.interface_counts(limits.max_interfaces_counted)
    sites, more_sites = pages(uow.sites.list_page, limits.max_sites)
    regions, more_regions = pages(uow.regions.list_page, limits.max_sites)
    tags, _ = pages(uow.tags.list_page, limits.max_devices)
    groups, _ = pages(uow.groups.list_page, limits.max_devices)
    return CatalogIndex(
        {d.id: d for d in devices}, interfaces, {s.id: s for s in sites}, RegionTree(regions),
        {t.id: t for t in tags}, {g.id: g for g in groups}, read_collectors(uow),
        more_devices or more_interfaces or more_sites or more_regions, stamp,
        more_devices, counts, counts_cut, uow.interfaces.last_changes(limits.max_devices),
    )  # fmt: skip


class IndexCache:
    """The last ``CatalogIndex``, brought up to date when the store's stamp moves."""

    def __init__(
        self, metadata: MetadataUnitOfWorkFactory, settings: QuerySettings | None = None
    ) -> None:
        """Bind the cache.

        Args:
            metadata: Opens a metadata unit of work.
            settings: Read bounds; defaults when ``None``.

        Returns:
            None

        Raises:
            None
        """
        self._metadata = metadata
        self._settings = settings or QuerySettings()
        self._lock = threading.Lock()
        self._index: CatalogIndex | None = None

    def get(self) -> CatalogIndex:
        """Return a current index, reading again only what a metadata change touched.

        Args:
            None

        Returns:
            CatalogIndex: The index, with collectors always fresh.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        with self._metadata() as uow:
            return self._current(uow)

    def inventory(self, *, include_retired: bool = False) -> Inventory:
        """Return what the device list needs, from the same copy (E.61 #22).

        Args:
            include_retired: Also return ``RETIRED`` devices (7.5).

        Returns:
            Inventory: The records, each in repository order, with every count.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        limits, cut = self._settings.limits, False
        with self._metadata() as uow:
            index = self._current(uow)
            places = uow.places.list_all(limit=limits.max_sites)
            found = [d for d in index.devices.values()
                     if include_retired or d.admin_state is not AdminState.RETIRED]  # fmt: skip
            if index.devices_cut:  # the copy may lack a device in use
                where = DeviceFilter(include_retired=include_retired)
                found, cut = pages(lambda p: uow.devices.list_page(p, where), limits.max_devices)
        return Inventory(
            tuple(found), cut, index.sites, index.regions, index.tags,
            tuple(sorted(index.collectors, key=lambda c: c.name)),
            index.counts, index.counts_cut, index.last_changes, {p.device_id: p for p in places},
        )  # fmt: skip

    def _current(self, uow: MetadataUnitOfWork) -> CatalogIndex:
        """Return the index as a unit of work sees the store; one thread at a time reads it.

        Args:
            uow: An open unit of work.

        Returns:
            CatalogIndex: The index.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        with self._lock:
            held = self._index
            if held is not None and held.stamp == uow.inventory_copy.stamp():
                index = replace(held, collectors=read_collectors(uow))
            else:
                index = read_index(uow, self._settings, held)
            self._index = index
        return index
