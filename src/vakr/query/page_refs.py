"""The devices and the sites that a custom page names, to link to (ADR-041, E.61 #13 and #14).

Dependencies:
    vakr.logic.natural: The order of names.
    vakr.query.catalog_index, section_views: The inventory, and the shapes.

Safety:
    Pure; display names only.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> from vakr.query.catalog_index import IndexCache
    >>> beside(IndexCache(memory_uow_factory()).get(), None)
    (None, None)
"""

from typing import Any

from vakr.domain.enums import AdminState
from vakr.domain.ids import SiteId
from vakr.domain.inventory import Device
from vakr.logic.natural import natural_key
from vakr.query.catalog_index import CatalogIndex
from vakr.query.section_views import DeviceRef, SiteRef
from vakr.query.views import StatusView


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
