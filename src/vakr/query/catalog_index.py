"""A bounded in-memory index of the inventory, reused until metadata changes (12.1, 12.9).

Global search, the global interface list, rankings, and the overview all
need the whole inventory: names to match, sites, regions and carriers to group
by, annotations to filter on. At MVP scale (100 devices, a few thousand
discovered interfaces) one bounded read of every repository is cheap, and
``MetadataUnitOfWork.change_counter`` tells when it is stale, so
``IndexCache`` keeps the last index and rereads only after a change
(collectors are not counted, so they are always reread; there are few).
Reads stop at the E.29 bounds (5,000 devices, 20,000 interfaces, 10,000
sites and as many regions) and say so with ``truncated`` rather than growing
without limit.

A region filter means the sites in that region and in every region inside it
(META-014). ``sites_at`` works those sites out once for each request.

Create one cache per process and share it; it is thread-safe.

Dependencies:
    vakr.ports.metadata: Repositories and the change counter.
    vakr.query.snapshot, settings: Bounded paging and limits.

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
from typing import Any, Protocol
from uuid import UUID

from vakr.domain.catalog import Collector, Group, Tag
from vakr.domain.errors import NotFoundError
from vakr.domain.ids import DeviceId, GroupId, InterfaceId, RegionId, SiteId, TagId
from vakr.domain.interfaces import Interface
from vakr.domain.inventory import Device, Site
from vakr.domain.paging import MAX_PAGE_LIMIT
from vakr.domain.region_tree import RegionRef, RegionTree
from vakr.logic.natural import natural_key
from vakr.ports.metadata import (
    DeviceFilter,
    InterfaceFilter,
    MetadataUnitOfWork,
    MetadataUnitOfWorkFactory,
)
from vakr.query.settings import QuerySettings
from vakr.query.snapshot import pages


class Named(Protocol):
    """A record with a UUID and a display name (tags, groups)."""

    @property
    def id(self) -> UUID:
        """The record's UUID.

        Args:
            None

        Returns:
            UUID: The ID.

        Raises:
            None
        """
        ...

    @property
    def name(self) -> str:
        """The record's display name.

        Args:
            None

        Returns:
            str: The name.

        Raises:
            None
        """
        ...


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
        stamp: The change counter the index was read at.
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
    stamp: int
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


def read_index(uow: MetadataUnitOfWork, settings: QuerySettings, stamp: int) -> CatalogIndex:
    """Read the bounded index in one unit of work.

    Args:
        uow: An open unit of work; nothing is written.
        settings: Read bounds (E.29).
        stamp: The change counter seen in this unit of work.

    Returns:
        CatalogIndex: The index.

    Raises:
        StorageError: If the store cannot be read.
    """
    limits = settings.limits
    devices, more_devices = pages(
        lambda p: uow.devices.list_page(p, DeviceFilter(include_retired=True)), limits.max_devices
    )
    interfaces, more_interfaces = pages(
        lambda p: uow.interfaces.list_page(p, InterfaceFilter(include_retired=True)),
        limits.max_interfaces_counted,
    )
    sites, more_sites = pages(uow.sites.list_page, limits.max_sites)
    regions, more_regions = pages(uow.regions.list_page, limits.max_sites)
    tags, _ = pages(uow.tags.list_page, limits.max_devices)
    groups, _ = pages(uow.groups.list_page, limits.max_devices)
    return CatalogIndex(
        {d.id: d for d in devices},
        tuple(interfaces),
        {s.id: s for s in sites},
        RegionTree(regions),
        {t.id: t for t in tags},
        {g.id: g for g in groups},
        read_collectors(uow),
        more_devices or more_interfaces or more_sites or more_regions,
        stamp,
    )


class IndexCache:
    """The last ``CatalogIndex``, reread when the change counter moves."""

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
        """Return a current index, rereading only after a metadata change.

        Args:
            None

        Returns:
            CatalogIndex: The index, with collectors always fresh.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        with self._metadata() as uow:
            stamp = uow.change_counter()
            with self._lock:
                cached = self._index
            if cached is not None and cached.stamp == stamp:
                index = replace(cached, collectors=read_collectors(uow))
            else:
                index = read_index(uow, self._settings, stamp)
        with self._lock:
            self._index = index
        return index
