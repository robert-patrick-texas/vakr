"""Which records of vakr's may be the same as one of hirdir's, before a key says so (META-019).

Compared once, for records that don't carry each other's key yet (E.43 #8): a
region by its path, else its name; a site by its code, else its name; a device
by vakr's ID in hirdir's registration, by its names and by its address. Capitals
don't count. vakr's retired records are compared too.

A fit is no match. A person confirms each one, and until then the record waits.

Dependencies:
    vakr.inventory.source.records, stored: Both sides.

Safety:
    Pure.

Example:
    >>> from vakr.inventory.source.records import SourceSite
    >>> sites_that_fit(SourceSite("s1", None, "Example Alpha", "exa"), {})
    {}
"""

from collections.abc import Collection, Mapping
from uuid import UUID

from vakr.domain.inventory import Device, Site
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import Region
from vakr.inventory.source.records import SourceDevice, SourceRegion, SourceSite


def regions_that_fit(
    path: Collection[str], region: SourceRegion, stored: Mapping[UUID, Region]
) -> dict[UUID, str]:
    """Find the regions of vakr's that may be one of hirdir's.

    Args:
        path: The names on its path in hirdir, the top one first and its own last.
        region: The region in hirdir.
        stored: vakr's regions.

    Returns:
        dict[UUID, str]: What agrees, by region: those with the path, else with the name.

    Raises:
        None
    """
    free = [r for r in stored.values() if r.hid is None]
    tree, wanted = RegionTree(stored.values()), [n.casefold() for n in path]
    same: dict[UUID, str] = {}
    for r in free:
        if [n.casefold() for n in tree.names(r.id)] == wanted:
            same[r.id] = "path"
    if not same:
        same.update((r.id, "name") for r in free if r.name.casefold() == region.name.casefold())
    return same


def sites_that_fit(site: SourceSite, stored: Mapping[UUID, Site]) -> dict[UUID, str]:
    """Find the sites of vakr's that may be one of hirdir's.

    Args:
        site: The site in hirdir.
        stored: vakr's sites.

    Returns:
        dict[UUID, str]: What agrees, by site: those with the code, else with the name.

    Raises:
        None
    """
    free = [s for s in stored.values() if s.hid is None]
    same: dict[UUID, str] = {}
    same.update((s.id, "code") for s in free if (s.code or "").casefold() == site.code.casefold())
    if not same:
        same.update((s.id, "name") for s in free if s.name.casefold() == site.name.casefold())
    return same


def devices_that_fit(
    device: SourceDevice, known_as: str | None, stored: Mapping[UUID, Device]
) -> dict[UUID, str]:
    """Find the devices of vakr's that may be one of hirdir's.

    Args:
        device: The device in hirdir.
        known_as: vakr's ID in hirdir's registration, if hirdir has one.
        stored: vakr's devices.

    Returns:
        dict[UUID, str]: What agrees, by device: the one with that ID, else each with a
        name or the address.

    Raises:
        None
    """
    free = [d for d in stored.values() if d.hid is None]
    found: dict[UUID, str] = {}
    found.update((d.id, "ID") for d in free if str(d.id) == (known_as or "").lower())
    if found:
        return found
    names = {n.casefold() for n in (device.name, device.hostname, device.fqdn) if n}
    # vakr may poll a device by its host name too. sysName comes with the match itself.
    places = {a.casefold() for a in (device.address, device.fqdn, device.hostname) if a}
    for d in free:
        agrees = [word for word, same in (("name", d.name.casefold() in names),
                                          ("address", d.poll_address.casefold() in places))
                  if same]  # fmt: skip
        if agrees:
            found[d.id] = " and ".join(agrees)
    return found
