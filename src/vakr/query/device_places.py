"""Where a device is: its site, the site's region, and its place in our order (META-006, E.60).

Dependencies:
    vakr.query.snapshot: The inventory read for a view.

Safety:
    Pure. A device without a site says so; nothing is guessed.

Example:
    >>> site_and_region.__name__
    'site_and_region'
"""

from vakr.domain.inventory import Device, Site
from vakr.query.snapshot import Inventory
from vakr.query.views import Reading, missing


def site_and_region(inventory: Inventory, site: Site | None) -> tuple[Reading, Reading]:
    """Return a device's site and the path of that site's region (META-006, META-014).

    Args:
        inventory: The sites and the regions.
        site: The device's site, if any.

    Returns:
        tuple[Reading, Reading]: The site's name and its region's path.

    Raises:
        None
    """
    if site is None:
        return missing("no site assigned"), missing("no site assigned")
    region = inventory.regions.ref(site.region_id)
    return Reading(site.name, site.name), (
        Reading(region.path, region.path) if region else missing("the site is in no region")
    )


def our_place(inventory: Inventory, device: Device) -> tuple[int | None, bool]:
    """Return a device's number and key mark in our order of its site's devices.

    A place holds at the site where it was given, so a device that moved to another site
    has none there (E.60 #22).

    Args:
        inventory: The stored places.
        device: The device.

    Returns:
        tuple[int | None, bool]: The number, if any, and the key mark.

    Raises:
        None
    """
    found = inventory.places.get(device.id)
    if found is None or found.site_id != device.site_id:
        return None, False
    return found.place, found.key
