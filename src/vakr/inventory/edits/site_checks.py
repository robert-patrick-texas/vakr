"""What a site edit is checked for: its name, its code, its region, and advice (META-015, E.41).

Dependencies:
    vakr.inventory.places, placing_sites: References, and a name that sites share.
    vakr.inventory.edits.ownership: How a message names an owner.

Safety:
    Runs inside the caller's unit of work. Messages never echo a description.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> with memory_uow_factory()() as uow:
    ...     require_free_keys(uow, SiteEntry("", "lab"), None, None)
"""

from vakr.domain.ids import RegionId, SiteId
from vakr.domain.inventory import Site
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import fold_case, join_path, name_problem
from vakr.inventory.edits.file_texts import file_advice
from vakr.inventory.edits.ownership import owner_text
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import SiteEntry
from vakr.inventory.places import RegionNames, site_path
from vakr.inventory.placing_sites import shared_name
from vakr.inventory.reads import all_regions, all_sites
from vakr.inventory.snapshot import Snapshot
from vakr.inventory.writes import retired_region
from vakr.ports.metadata import MetadataUnitOfWork


def require_free_keys(
    uow: MetadataUnitOfWork, entry: SiteEntry, region_id: RegionId | None, self_id: SiteId | None
) -> None:
    """Refuse a name or a code another site has, retired or not, and a new ``>`` (CONF-008, E.41).

    Args:
        uow: The open unit of work.
        entry: The site as the edit leaves it.
        region_id: The region it is in then; a name is unique in its region.
        self_id: The site being changed, or ``None``.

    Returns:
        None

    Raises:
        InventoryError: At ``name`` and ``code``.
    """
    stored = uow.sites.get(self_id) if self_id else None
    why = name_problem(entry.name, stored.name if stored else None)
    problems = [Issue("name", why)] if why else []
    code, tree = entry.code and fold_case(entry.code), RegionTree(all_regions(uow))
    for other in all_sites(uow):
        here = (other.region_id, other.name) == (region_id, entry.name)
        taken = [("name", entry.name)] if here else []
        if code and other.code and fold_case(other.code) == code:
            taken.append(("code", other.code))
        state = ", retired: restore it instead" if other.retired else ""
        owner = owner_text(other.managed_by)
        if other.id != self_id:
            path = join_path(site_path(tree, other))
            problems += [Issue(field, f"{value!r} is already the {field} of site {path} "
                                      f"({owner}{state})") for field, value in taken]  # fmt: skip
    if problems:
        raise InventoryError("site", problems)


def region_of(regions: RegionNames, entry: SiteEntry, stored: Site | None) -> RegionId | None:
    """Return the region an edit puts a site in.

    A site that keeps its region is not checked again, so a retired site in a
    retired region can still be changed.

    Args:
        regions: The names of the stored regions.
        entry: The site as the edit leaves it.
        stored: The site being changed, or ``None``.

    Returns:
        RegionId | None: The region's ID, if any.

    Raises:
        InventoryError: At ``region`` when the text names no region in use, or several.
    """
    if stored is not None and entry.region == regions.write(stored.region_id):
        return stored.region_id
    if why := regions.problem(entry.region):
        raise InventoryError("site", [Issue("region", why)])
    return regions.read(entry.region)


def require_open_region(uow: MetadataUnitOfWork, site: Site) -> None:
    """Refuse a site in use in a retired region, read again after the write (E.41 #7, #8).

    Args:
        uow: The unit of work, after the site's write.
        site: The site as stored.

    Returns:
        None

    Raises:
        InventoryError: At ``region`` when that region is retired now.
    """
    if why := retired_region(uow, site):
        raise InventoryError("site", [Issue("region", why)])


def site_advice(
    uow: MetadataUnitOfWork, before: Snapshot, old: Site | None, new: Site
) -> tuple[Issue, ...]:
    """Warn about a name that another site has, and about texts of the file that stop working.

    Args:
        uow: The unit of work, after the site's write.
        before: The regions and sites before it.
        old: The site before the change, or ``None`` for a new one.
        new: The site as stored.

    Returns:
        tuple[Issue, ...]: Warnings at ``name`` and ``code``.

    Raises:
        StorageError: If the store cannot be read.
    """
    place = (new.name, new.region_id, new.retired)
    moved = old is None or (old.name, old.region_id, old.retired) != place
    if not moved and old is not None and old.code == new.code:
        return ()
    found = []
    if moved:
        tree, alike = (
            RegionTree(all_regions(uow)),
            [s for s in all_sites(uow) if s.name == new.name],
        )
        if why := shared_name(new, alike, tree):
            found.append(Issue("name", why))
    return (*found, *file_advice(uow, before, "name" if moved else "code"))
