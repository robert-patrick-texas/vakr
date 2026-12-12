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
from vakr.domain.ids import SiteId
from vakr.domain.inventory import Site
from vakr.domain.ownership import API_MANAGED
from vakr.domain.paging import PageRequest
from vakr.domain.region_tree import RegionRef
from vakr.inventory.edits.device_writes import Author
from vakr.inventory.edits.records import audit
from vakr.inventory.edits.site_checks import (
    region_of,
    require_free_keys,
    require_open_region,
    site_advice,
)
from vakr.inventory.edits.site_fields import SITE_KEYS
from vakr.inventory.errors import Issue
from vakr.inventory.model import SiteEntry
from vakr.inventory.places import RegionNames, load_site_names
from vakr.inventory.plan_model import diff
from vakr.inventory.reads import MAX_DEVICES, all_pages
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
    region_id = region_of(regions, entry, site)
    require_free_keys(uow, entry, region_id, site.id)
    old_text = load_site_names(uow).write(site.id)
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
    moved = (site.name, site.region_id) != (new.name, new.region_id)
    filed = file_device_count(uow, site.id) if held and moved else 0
    advice = site_advice(uow, site, new, old_text, filed)
    return SiteRecord(new, held, regions.ref(region_id), details, advice)
