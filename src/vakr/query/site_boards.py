"""``SiteBoards``: every site at a glance, from one read of the stores (E.60 #15 to #17).

Every device is judged once, as for the device list, and then grouped by its
site. The kind of a device is the type of the model that vakr recognizes from the
catalog, else the type that hirdir gives the device. vakr never guesses one from a
name: a device with neither is ``Kind not known``.

Dependencies:
    vakr.query.device_scope: Every device judged once.
    vakr.query.device_kinds, hardware_rows: The kind, and the models recognized, in one read.

Safety:
    Read-only and bounded (E.29): one read of the hardware for each 1,000 devices, and one
    read of "since when" for the devices that are listed by name.

Example:
    >>> NO_SITE
    'No site'
"""

from collections.abc import Callable, Collection, Mapping, Sequence
from datetime import datetime

from vakr.domain.device_terms import UNKNOWN_KIND
from vakr.domain.enums import StatusBucket
from vakr.domain.ids import DeviceId, SiteId
from vakr.domain.inventory import Device
from vakr.logic.natural import natural_key
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.query.delays import Select
from vakr.query.device_kinds import kind_of
from vakr.query.device_order import ordered
from vakr.query.hardware_memory import HardwareMemory
from vakr.query.hardware_rows import types_seen
from vakr.query.listing import DeviceListRequest, DeviceSort, bucket_counts
from vakr.query.overview_parts import state_counts
from vakr.query.site_views import (
    TROUBLE_SHOWN,
    KindCount,
    SiteBoardView,
    SiteSummary,
    TroubleRow,
)
from vakr.query.snapshot import Inventory
from vakr.query.views import DeviceRow

NO_SITE = "No site"

type Dated = Callable[[Sequence[DeviceRow], Inventory, datetime], tuple[DeviceRow, ...]]
"""Adds to the rows of a page what is read for them alone, such as since when."""


def in_trouble(row: DeviceRow) -> bool:
    """Tell whether a device needs a look.

    Args:
        row: The device's row.

    Returns:
        bool: True in the Attention bucket.

    Raises:
        None
    """
    return row.status.bucket is StatusBucket.ATTENTION


def _kind_counts(rows: Sequence[DeviceRow], kinds: Mapping[DeviceId, str]) -> tuple[KindCount, ...]:
    """Count a site's devices by kind.

    Args:
        rows: The site's devices.
        kinds: Each device's kind.

    Returns:
        tuple[KindCount, ...]: Kinds with trouble first, then by name, the unknown one last.

    Raises:
        None
    """
    groups: dict[str, list[DeviceRow]] = {}
    for row in rows:
        groups.setdefault(kinds[row.device_id], []).append(row)
    found = [
        KindCount(kind, kind != UNKNOWN_KIND, len(group), sum(map(in_trouble, group)),
                  state_counts(group))
        for kind, group in groups.items()
    ]  # fmt: skip
    return tuple(sorted(found, key=lambda k: (-k.trouble, not k.known, natural_key(k.kind))))


def board_of(
    inv: Inventory, rows: Sequence[DeviceRow], kinds: Mapping[DeviceId, str],
    dated: Callable[[Sequence[DeviceRow]], Sequence[DeviceRow]],
    empty: Collection[SiteId] = (),
) -> tuple[SiteSummary, ...]:  # fmt: skip
    """Group devices by their site, each site at a glance.

    Args:
        inv: The devices, the sites and the regions.
        rows: The devices: all of them, or those that a section covers (E.63 #31).
        kinds: Each device's kind.
        dated: Adds since when to the rows that are listed by name.
        empty: Sites that are there also without a device.

    Returns:
        tuple[SiteSummary, ...]: The sites by region and name; the devices without one last.

    Raises:
        None
    """
    devices = {d.id: d for d in inv.devices}
    groups: dict[SiteId | None, list[DeviceRow]] = {site: [] for site in empty}
    for row in rows:
        site = devices[row.device_id].site_id
        groups.setdefault(site if site in inv.sites else None, []).append(row)
    named = {key: ordered(filter(in_trouble, some), DeviceSort.STATUS)[:TROUBLE_SHOWN]
             for key, some in groups.items()}  # fmt: skip
    since = {r.device_id: r.status_since for r in dated([r for some in named.values()
                                                         for r in some])}  # fmt: skip
    sites = [_summary(inv, key, some, kinds, [_trouble(r, kinds, since) for r in named[key]])
             for key, some in groups.items()]  # fmt: skip
    return tuple(sorted(sites, key=_place))


class SiteBoards:
    """Every site at a glance, over the ports."""

    def __init__(self, select: Select, dated: Dated, metadata: MetadataUnitOfWorkFactory,
                 hardware: HardwareMemory) -> None:  # fmt: skip
        """Bind the service.

        Args:
            select: Judges the devices.
            dated: Adds since when to the rows that are listed by name.
            metadata: Opens a metadata unit of work; only reads are made.
            hardware: What the process knows of each device's model.

        Returns:
            None

        Raises:
            None
        """
        self._select, self._dated = select, dated
        self._metadata, self._hardware = metadata, hardware

    def view(self) -> SiteBoardView:
        """Return every site in use, with its counts and its trouble.

        Args:
            None

        Returns:
            SiteBoardView: The sites.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        judged = self._select(None, DeviceListRequest()).judged
        inv, now = judged.inv, judged.view.generated_at
        devices = {d.id: d for d in inv.devices}
        return SiteBoardView(
            board_of(
                inv,
                judged.rows,
                self._kinds(judged.rows, devices),
                lambda rows: self._dated(rows, inv, now),
                [s.id for s in inv.sites.values() if not s.retired],
            ),
            len(judged.rows),
            judged.view.counts,
            judged.view.health,
            inv.truncated,
            now,
        )

    def _kinds(self, rows: Sequence[DeviceRow], devices: Mapping[DeviceId, Device]
               ) -> dict[DeviceId, str]:  # fmt: skip
        """Name each device's kind.

        Args:
            rows: Every device.
            devices: The devices by ID.

        Returns:
            dict[DeviceId, str]: The kind of each.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        seen = types_seen(self._metadata, rows, self._hardware)
        return {r.device_id: kind_of(devices[r.device_id], seen) for r in rows}


def _place(site: SiteSummary) -> tuple[object, ...]:
    """Return the sort key of a site: region, then name; the devices without a site last.

    Args:
        site: The site.

    Returns:
        tuple[object, ...]: Smaller sorts first.

    Raises:
        None
    """
    region = natural_key(site.region or "")
    return site.site_id is None, site.region is None, region, natural_key(site.name), str(
        site.site_id)  # fmt: skip


def _trouble(row: DeviceRow, kinds: Mapping[DeviceId, str],
             since: Mapping[DeviceId, datetime | None]) -> TroubleRow:  # fmt: skip
    """Return one device in trouble.

    Args:
        row: Its row.
        kinds: Each device's kind.
        since: Since when each listed device is Down, where known.

    Returns:
        TroubleRow: The device.

    Raises:
        None
    """
    key = row.device_id
    return TroubleRow(key, row.name, kinds[key], row.status, since.get(key), row.key_device,
                      row.place)  # fmt: skip


def _summary(inv: Inventory, key: SiteId | None, rows: Sequence[DeviceRow],
             kinds: Mapping[DeviceId, str], trouble: Sequence[TroubleRow]
             ) -> SiteSummary:  # fmt: skip
    """Return one site's counts.

    Args:
        inv: The sites and the regions.
        key: The site, or ``None`` for the devices without one.
        rows: Its devices.
        kinds: Each device's kind.
        trouble: Its devices in trouble that are listed by name.

    Returns:
        SiteSummary: The site.

    Raises:
        None
    """
    site = inv.sites[key] if key is not None else None
    region = inv.regions.ref(site.region_id) if site is not None else None
    return SiteSummary(
        key,
        site.name if site else NO_SITE,
        site.code if site else None,
        region.path if region else None,
        len(rows),
        bucket_counts(rows),
        state_counts(rows),
        _kind_counts(rows, kinds),
        tuple(trouble),
        sum(map(in_trouble, rows)),
    )
