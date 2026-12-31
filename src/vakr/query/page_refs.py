"""The devices and the sites that a custom page names, to link to (ADR-041, E.61 #13 and #14).

Dependencies:
    vakr.logic.natural: The order of names.
    vakr.query.catalog_index, device_order, section_views: The inventory, our order, and the
    shapes.

Safety:
    Pure; display names only.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> from vakr.query.catalog_index import IndexCache
    >>> beside(IndexCache(memory_uow_factory()).get(), None)
    (None, None)
"""

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from vakr.domain.dashboard_kinds import MAX_GROUP
from vakr.domain.enums import AdminState
from vakr.domain.ids import SiteId
from vakr.domain.inventory import Device
from vakr.logic.natural import natural_key
from vakr.query.catalog_index import CatalogIndex
from vakr.query.device_order import DeviceSort, ordered
from vakr.query.page_devices import Selector
from vakr.query.section_views import DeviceRef, SelectionView, SiteRef
from vakr.query.views import DeviceRow, StatusView

PLACES = frozenset({"squares", "strips"})
"""The plots that show states and no latency, so the worst state comes first."""


def device_ref(index: CatalogIndex, device: Device, status: StatusView | None = None) -> DeviceRef:
    """Name one device with its site.

    Args:
        index: The inventory.
        device: The device.
        status: Its state, for a section that draws states.

    Returns:
        DeviceRef: The name.

    Raises:
        None
    """
    site = index.sites.get(device.site_id) if device.site_id else None
    label = index.site_label(site) if site else None
    return DeviceRef(device.id, device.name, device.site_id, label, status)


def drawn_ref(index: CatalogIndex, row: DeviceRow, look: str) -> DeviceRef:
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


def group_of(
    index: CatalogIndex, selector: Selector, rows: Sequence[DeviceRow], offset: int
) -> SelectionView:
    """Name the devices of one graph of a group, in our order: no line moves with a state.

    Args:
        index: The inventory.
        selector: The section's devices.
        rows: The rows of those devices.
        offset: Devices to pass over, for the next part.

    Returns:
        SelectionView: The words, the counts, and at most ``MAX_GROUP`` devices.

    Raises:
        None
    """
    part = ordered(rows, DeviceSort.OURS)[offset : offset + MAX_GROUP]
    named = tuple(device_ref(index, index.devices[row.device_id]) for row in part)
    more = max(len(rows) - offset - len(named), 0)
    return SelectionView(selector.text, len(rows), len(rows), more, named, terms=selector.words)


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
