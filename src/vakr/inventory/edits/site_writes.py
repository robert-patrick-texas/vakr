"""The shared steps of a site write: checks, the device count, and the audit (META-006, E.37).

``SiteEditor`` reads and writes sites through these. A name belongs to one
site, retired or not (the natural key). A removal is refused while any
device, retired ones included, names the site. The devices are counted
by the list's total, without reading them, after the write, inside the
write transaction, which sees every committed change, so a device moved in
meanwhile is counted too. A rename warns when ``inventory.toml`` manages
devices at the site, because the file names a site by name; only a rename
reads the site's devices (at most 10,000, E.26).

Dependencies:
    vakr.inventory.edits: Fields, ownership, records.
    vakr.ports.metadata: The unit of work and the device filter.

Safety:
    Audit summaries never echo a description. Runs inside the caller's unit of work.

Example:
    >>> SiteInUseError("dal1", 2).devices
    2
"""

from dataclasses import dataclass, replace

from vakr.domain.enums import ManagedByKind
from vakr.domain.errors import DomainError, StorageError
from vakr.domain.ids import RegionId, SiteId
from vakr.domain.inventory import Site
from vakr.domain.ownership import API_MANAGED
from vakr.domain.paging import PageRequest
from vakr.domain.region_tree import RegionRef
from vakr.domain.regions import fold_case, name_problem
from vakr.inventory.edits.device_writes import Author
from vakr.inventory.edits.ownership import owner_text
from vakr.inventory.edits.records import audit
from vakr.inventory.edits.site_fields import SITE_KEYS
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import SiteEntry
from vakr.inventory.places import RegionNames
from vakr.inventory.plan_model import diff
from vakr.inventory.reads import MAX_DEVICES, all_pages, all_sites
from vakr.inventory.writes import retired_region
from vakr.ports.metadata import MetadataUnitOfWork
from vakr.ports.metadata.filters import DeviceFilter

SITE_EDIT_KEYS = (*SITE_KEYS, "retired")
"""What a site change may set: the ``[[sites]]`` keys but ``uuid``, and ``retired``."""


class SiteInUseError(DomainError):
    """A site that devices still name cannot be removed (E.37; 409 ``refused`` in the API).

    Attributes:
        devices: How many devices name it, retired ones included.
    """

    def __init__(self, name: str, devices: int) -> None:
        """Build the refusal.

        Args:
            name: The site.
            devices: How many devices name it.

        Returns:
            None

        Raises:
            None
        """
        super().__init__(f"site {name} still holds {devices} device(s), retired ones included: "
                         "move them to another site first, in inventory.toml for a device "
                         "it manages")  # fmt: skip
        self.devices = devices


@dataclass(frozen=True, slots=True)
class SiteRecord:
    """A site as an edit left it.

    Attributes:
        site: The site.
        devices: How many devices name it, retired ones included.
        region: The region it is directly in, if any (META-014).
        changes: What the edit changed; empty when nothing did.
        warnings: Advice that did not block the edit, by field.
    """

    site: Site
    devices: int
    region: RegionRef | None = None
    changes: tuple[str, ...] = ()
    warnings: tuple[Issue, ...] = ()


def site_details(
    site: Site, entry: SiteEntry, retired: bool, regions: RegionNames
) -> tuple[str, ...]:
    """List what a change does, in field order; a description is never echoed.

    Args:
        site: The stored site.
        entry: The site as the change leaves it.
        retired: Its new state.
        regions: The names of the stored regions.

    Returns:
        tuple[str, ...]: Lines such as ``region: none -> US-South``.

    Raises:
        None
    """
    lines = list(diff([("name", site.name, entry.name), ("code", site.code, entry.code),
                       ("region", regions.write(site.region_id), regions.same(entry.region)),
                       ("time_zone", site.time_zone, entry.time_zone)]))  # fmt: skip
    if site.description != entry.description:
        lines.append("description changed")
    return (*lines, *diff([("retired", site.retired, retired)]))


def device_count(uow: MetadataUnitOfWork, site_id: SiteId) -> int:
    """Count the devices that name a site, retired ones included: one page's total, no records.

    Args:
        uow: The open unit of work.
        site_id: The site.

    Returns:
        int: How many there are.

    Raises:
        StorageError: If the store gives no total; a missing count is never zero.
    """
    where = DeviceFilter(site_id=site_id, include_retired=True)
    total = uow.devices.list_page(PageRequest(limit=1), where).total
    if total is None:  # every metadata list fills it (the port's contract)
        raise StorageError("the metadata store did not count a site's devices", retryable=False)
    return total


def file_device_count(uow: MetadataUnitOfWork, site_id: SiteId) -> int:
    """Count the devices at a site that ``inventory.toml`` manages; read only for a rename.

    Args:
        uow: The open unit of work.
        site_id: The site.

    Returns:
        int: How many there are.

    Raises:
        StorageError: If the site holds more than ``MAX_DEVICES`` devices (E.26).
    """
    where = DeviceFilter(site_id=site_id, include_retired=True)
    found = all_pages(lambda page: uow.devices.list_page(page, where), MAX_DEVICES, "devices")
    return sum(d.managed_by.kind is not ManagedByKind.API for d in found)


def require_free_keys(uow: MetadataUnitOfWork, entry: SiteEntry, self_id: SiteId | None) -> None:
    """Refuse a name or a code another site has, retired or not, and a new ``>`` (CONF-008, E.41).

    Args:
        uow: The open unit of work.
        entry: The site as the edit leaves it.
        self_id: The site being changed, or ``None``.

    Returns:
        None

    Raises:
        InventoryError: At ``name`` and ``code``.
    """
    stored = uow.sites.get(self_id) if self_id else None
    why = name_problem(entry.name, stored.name if stored else None)
    problems = [Issue("name", why)] if why else []
    code = entry.code and fold_case(entry.code)
    for other in all_sites(uow):
        taken = [("name", entry.name)] if other.name == entry.name else []
        if code and other.code and fold_case(other.code) == code:
            taken.append(("code", other.code))
        state = ", retired: restore it instead" if other.retired else ""
        owner = owner_text(other.managed_by)
        if other.id != self_id:
            problems += [Issue(field, f"{value!r} is already the {field} of site {other.id} "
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


def _rename_warnings(site: Site, entry: SiteEntry, filed: int) -> tuple[Issue, ...]:
    """Warn that ``inventory.toml`` names a renamed site's devices by the old name.

    Args:
        site: The site before the change.
        entry: The site after it.
        filed: Devices at the site that ``inventory.toml`` manages.

    Returns:
        tuple[Issue, ...]: One warning at ``name``, or none.

    Raises:
        None
    """
    if not filed or site.name == entry.name:
        return ()
    why = (f"{filed} device(s) that inventory.toml manages name this site; change their "
           f"site to {entry.name!r} there before the next `vakr inventory apply`")  # fmt: skip
    return (Issue("name", why),)


def store_site(
    uow: MetadataUnitOfWork,
    site: Site,
    entry: SiteEntry,
    retired: bool,
    details: tuple[str, ...],
    author: Author,
    regions: RegionNames,
) -> SiteRecord:
    """Write a checked site change, then refuse a removal while devices name the site.

    Args:
        uow: The open unit of work.
        site: The stored site, with the version the change is based on.
        entry: The site as the change leaves it.
        retired: Its new state.
        details: The change lines.
        author: Who changes it, and when.
        regions: The names of the stored regions.

    Returns:
        SiteRecord: The stored site.

    Raises:
        InventoryError: A taken name or code, or a region that can't be used (422).
        ConflictError: A stale version (409).
        SiteInUseError: A removal while devices name the site (409).
    """
    require_free_keys(uow, entry, site.id)
    region_id = region_of(regions, entry, site)
    new = uow.sites.update(replace(
        site, name=entry.name, code=entry.code, region_id=region_id, time_zone=entry.time_zone,
        description=entry.description, retired=retired), writer=API_MANAGED)  # fmt: skip
    require_open_region(uow, new)
    held = device_count(uow, site.id)  # after the write, so it counts what is committed now
    removing = retired and not site.retired
    if removing and held:
        raise SiteInUseError(site.name, held)
    action = "site.retire" if removing else "site.update"
    audit(uow, author.now, author.actor, action, ("site", site.id),
          f"{site.name}: {'; '.join(details)}", author.request_id)  # fmt: skip
    filed = file_device_count(uow, site.id) if held and site.name != entry.name else 0
    return SiteRecord(new, held, regions.ref(region_id), details,
                      _rename_warnings(site, entry, filed))  # fmt: skip
