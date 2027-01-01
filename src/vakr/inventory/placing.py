"""Where everything in an inventory file is once it is applied: regions, sites, devices (E.41).

``place`` lays the regions and sites of a file over the stored ones and reads
each reference among all of them. ``validate`` reports its problems, the plan
compares its records with the stored ones, and an apply writes them, so the
three never read one text in two ways.

It reads the collectors that each device names, too (``collectors``, E.88).

Dependencies:
    vakr.inventory.placing_regions, placing_sites: The rules of each kind.
    vakr.inventory.places: References.

Safety:
    Pure: no I/O. One index answers every reference.

Example:
    >>> from vakr.inventory.model import InventoryFile, RegionEntry, SiteEntry
    >>> inv = InventoryFile("x", regions=(RegionEntry("regions[0]", "EMEA"),),
    ...                     sites=(SiteEntry("sites[0]", "lab", region="emea"),))
    >>> found = place(inv, EMPTY, FILE_OWNER)
    >>> found.region_text(found.sites["sites[0]"].record.region_id), found.problems
    ('EMEA', ())
"""

from collections import Counter
from dataclasses import dataclass, replace
from uuid import UUID

from vakr.domain.catalog import Collector
from vakr.domain.hidden import same_form
from vakr.domain.ids import RegionId, SiteId
from vakr.domain.inventory import Site
from vakr.domain.ownership import ManagedBy
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import Region, fold_case, join_path
from vakr.inventory.collectors import read_names
from vakr.inventory.errors import Issue
from vakr.inventory.model import IMPORT_OWNER, DeviceEntry, InventoryFile, SiteEntry
from vakr.inventory.ownership import locate_device
from vakr.inventory.places import RegionNames, SiteNames, site_path
from vakr.inventory.placing_match import Matcher, Scope, Spot
from vakr.inventory.placing_regions import place_regions
from vakr.inventory.placing_sites import check_sites, place_site, shared_names
from vakr.inventory.plan_model import Waiting
from vakr.inventory.snapshot import Snapshot, StoredDevice


@dataclass(frozen=True, slots=True)
class Placed:
    """A file laid over storage.

    Attributes:
        regions: The region of each ``[[regions]]`` entry, by its location.
        sites: The site of each ``[[sites]]`` entry, by its location.
        device_sites: The site each device entry names, by the entry's location.
        tree: Every region there will be.
        region_names: Their names.
        old_names: The names of the stored regions.
        site_names: The names of every site there will be.
        problems: Why the file can't be applied.
        warnings: Advice that does not block.
        repeats: How many regions and sites there will be of each name.
        devices: Each device entry with the exact names of its collectors, by its location.
        waiting: Choices for a collector that vakr does not know; a file's wait for it.
        collectors: The collectors that are expected to poll.
    """

    regions: dict[str, Spot[Region]]
    sites: dict[str, Spot[Site]]
    device_sites: dict[str, SiteId | None]
    tree: RegionTree
    region_names: RegionNames
    old_names: RegionNames
    site_names: SiteNames
    problems: tuple[Issue, ...]
    warnings: tuple[Issue, ...]
    repeats: Counter[tuple[str, str]]
    devices: dict[str, DeviceEntry]
    waiting: tuple[Waiting, ...]
    collectors: tuple[Collector, ...]

    def region_text(self, key: RegionId | None) -> str | None:
        """Name a region the way an export will.

        Args:
            key: The region, if any.

        Returns:
            str | None: The text.

        Raises:
            KeyError: If there is no such region.
        """
        return self.region_names.write(key)

    def path(self, record: Region | Site) -> tuple[str, ...]:
        """Return the names on the path of a placed record; a parent sorts before its inner ones.

        Args:
            record: A region or a site.

        Returns:
            tuple[str, ...]: The names, the top region first.

        Raises:
            NotFoundError: If its region is not in the tree.
        """
        if isinstance(record, Region):
            return self.tree.names(record.id)
        return site_path(self.tree, record)

    def worded(self, entry: DeviceEntry, stored: StoredDevice | None) -> DeviceEntry:
        """Return a device entry with its references in the form a stored one has, to compare them.

        Args:
            entry: The entry.
            stored: The stored device, if any.

        Returns:
            DeviceEntry: The entry; another text for the site or a collector of the device
            is no change.

        Raises:
            None
        """
        key = self.device_sites.get(entry.at)
        entry = self.devices.get(entry.at, entry)
        if key is None:
            return entry
        if stored is not None and stored.device.site_id == key:
            return replace(entry, site=stored.site)
        text = told_apart(stored.site if stored else None, self.site_names.write(key), key)
        return replace(entry, site=text)

    def moved(self, before: RegionId | None, after: RegionId | None
              ) -> tuple[str | None, str | None]:  # fmt: skip
        """Word a change of a parent or a region, by identity and not by text.

        Args:
            before: The region as it is stored.
            after: The region as the file has it.

        Returns:
            tuple[str | None, str | None]: The old and the new text; they are equal only
            when both are the same region.

        Raises:
            KeyError: If a region is not there.
        """
        if before == after:
            return None, None
        old = self.old_names.write(before)
        return old, told_apart(old, self.region_names.write(after), after)

    def title(self, record: Region | Site) -> str:
        """Return what a plan's line calls a region or a site: its path where its name repeats.

        Args:
            record: The placed record.

        Returns:
            str: The name or the path.

        Raises:
            None
        """
        kind = "region" if isinstance(record, Region) else "site"
        alone = self.repeats[kind, fold_case(record.name)] < 2
        return record.name if alone else join_path(self.path(record))


def told_apart(before: str | None, after: str | None, key: UUID | None) -> str | None:
    """Add the UUID to a text that names another record than the same text did before.

    Args:
        before: The old text.
        after: The new text.
        key: The record that the new text names.

    Returns:
        str | None: The new text, which never equals the old one unless both are ``None``.

    Raises:
        None
    """
    return f"{after} ({key})" if after is not None and after == before else after


def _read_collectors(
    inv: InventoryFile, snapshot: Snapshot, owner: ManagedBy, problems: list[Issue]
) -> tuple[dict[str, DeviceEntry], list[Waiting]]:
    """Read the collectors that each device entry names (E.88).

    A file is applied again and again, so a choice for a collector that is not there yet waits,
    and the device keeps its choices. An import is done once, so the same text is a problem there.

    Args:
        inv: The parsed file.
        snapshot: Stored records.
        owner: ``FILE_OWNER`` or ``IMPORT_OWNER``.
        problems: Problems are appended here.

    Returns:
        tuple[dict[str, DeviceEntry], list[Waiting]]: The entries by location, and what waits.

    Raises:
        None
    """
    entries: dict[str, DeviceEntry] = {}
    waiting: list[Waiting] = []
    for entry in inv.devices:
        row = owner == IMPORT_OWNER
        stored = locate_device(entry, snapshot.device_named)[0]
        read = read_names(entry, snapshot.collectors, stored, row=row)
        entries[entry.at] = read.entry
        problems += [*read.problems, *(read.unknown if row else ())]
        if not row:
            waiting += [Waiting(entry, f"{i.path.rsplit('.', 1)[1]}: {i.reason}; give its name, "
                                "because a position can change")
                        for i in read.unknown]  # fmt: skip
    return entries, waiting


def place(inv: InventoryFile, snapshot: Snapshot, owner: ManagedBy) -> Placed:
    """Lay a file's regions and sites over the stored ones, and read every reference.

    Args:
        inv: The parsed file.
        snapshot: Stored records; ``EMPTY`` for a node with no database yet.
        owner: ``FILE_OWNER``, or ``IMPORT_OWNER`` for an import.

    Returns:
        Placed: The records and references, with every problem.

    Raises:
        None
    """
    scope = Scope(owner)
    regions = place_regions(inv.regions, snapshot.tree, scope)
    names, problems = RegionNames(regions.tree), list(regions.problems)
    match, spots = Matcher(inv.sites, snapshot.sites, scope, same_form), {}
    clear: list[SiteEntry] = []
    for entry in inv.sites:
        if why := names.problem(entry.region):
            problems.append(Issue(f"{entry.at}.region", why))
        region_id = None if names.problem(entry.region) else names.read(entry.region)
        now, unclear = match.find(entry, region_id)
        if unclear:
            problems.append(Issue(f"{entry.at}.name", unclear))
        else:
            clear.append(entry)
        spots[entry.at] = place_site(entry, region_id, now, scope)
    final = {s.id: s for s in snapshot.sites} | {s.record.id: s.record for s in spots.values()}
    problems += check_sites(clear, spots, list(final.values()), regions.tree, scope)
    site_names = SiteNames(regions.tree, final.values())
    device_sites: dict[str, SiteId | None] = {}
    for device in inv.devices:
        if why := site_names.problem(device.site):
            problems.append(Issue(f"{device.at}.site", why))
        unread = site_names.problem(device.site) is not None
        device_sites[device.at] = None if unread else site_names.read(device.site)
    devices, waiting = _read_collectors(inv, snapshot, owner, problems)
    warnings = shared_names(spots, list(final.values()), regions.tree)
    repeats = Counter([*(("region", fold_case(r.name)) for r in regions.tree.regions),
                       *(("site", fold_case(s.name)) for s in final.values())])  # fmt: skip
    return Placed(
        regions.spots, spots, device_sites, regions.tree, names, RegionNames(snapshot.tree),
        site_names, tuple(problems), tuple(warnings), repeats, devices, tuple(waiting),
        snapshot.collectors,
    )  # fmt: skip
