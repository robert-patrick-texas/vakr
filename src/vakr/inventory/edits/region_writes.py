"""The shared steps of a region write: its checks, what it holds, and its change lines (E.41).

A region edit is checked twice. Before the write, every problem is listed by
field. After the write, inside the write transaction, the regions are read
again: the tree then holds every committed change, so a parent that was
retired or moved meanwhile refuses the edit, and nothing is committed (E.41
#7). What a retirement would leave inside the region is counted at that point
too.

Dependencies:
    vakr.domain.region_tree, regions: The rules of the tree and of a name.
    vakr.inventory.places: References to a region.

Safety:
    Change lines never echo a description. Runs inside the caller's unit of work.

Example:
    >>> RegionInUseError("Americas", sites=2, regions=1).sites
    2
"""

from dataclasses import dataclass, replace

from vakr.domain.enums import ManagedByKind
from vakr.domain.errors import DomainError
from vakr.domain.ids import RegionId
from vakr.domain.ownership import API_MANAGED
from vakr.domain.region_tree import RegionRef, RegionTree, join_path
from vakr.domain.regions import MAX_REGIONS, Region, name_problem
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import RegionEntry
from vakr.inventory.places import RegionNames
from vakr.inventory.plan_model import diff
from vakr.inventory.reads import all_regions, all_sites
from vakr.ports.metadata import MetadataUnitOfWork


class RegionInUseError(DomainError):
    """A region that holds a site or a region in use is not retired (E.41 #8; 409 ``refused``).

    Attributes:
        sites: Sites in use directly in it.
        regions: Regions in use directly in it.
    """

    def __init__(self, name: str, *, sites: int, regions: int) -> None:
        """Build the refusal.

        Args:
            name: The region.
            sites: Sites in use directly in it.
            regions: Regions in use directly in it.

        Returns:
            None

        Raises:
            None
        """
        super().__init__(f"region {name} still holds {sites} site(s) and {regions} region(s) "
                         "in use: move or retire them first")  # fmt: skip
        self.sites, self.regions = sites, regions


@dataclass(frozen=True, slots=True)
class RegionRecord:
    """A region as an edit left it.

    Attributes:
        region: The region.
        path: The names from the top region down, such as ``Americas > Central``.
        parent: The region it is directly inside, if any.
        sites: Sites in use directly in it.
        regions: Regions in use directly in it.
        changes: What the edit changed; empty when nothing did.
        warnings: Advice that did not block the edit, by field.
    """

    region: Region
    path: str
    parent: RegionRef | None
    sites: int
    regions: int
    changes: tuple[str, ...] = ()
    warnings: tuple[Issue, ...] = ()


def region_record(
    uow: MetadataUnitOfWork, region: Region, tree: RegionTree,
    changes: tuple[str, ...] = (), warnings: tuple[Issue, ...] = (),
) -> RegionRecord:  # fmt: skip
    """Describe a stored region and count what it holds.

    Args:
        uow: The open unit of work.
        region: The region.
        tree: Every region.
        changes: What an edit changed.
        warnings: Advice.

    Returns:
        RegionRecord: The record.

    Raises:
        StorageError: If the store cannot be read.
    """
    sites = sum(s.region_id == region.id and not s.retired for s in all_sites(uow))
    regions = sum(r.parent_id == region.id and not r.retired for r in tree.regions)
    path, parent = join_path(tree.names(region.id)), tree.ref(region.parent_id)
    return RegionRecord(region, path, parent, sites, regions, changes, warnings)


def region_details(
    region: Region, entry: RegionEntry, retired: bool, names: RegionNames
) -> tuple[str, ...]:
    """List what a change does, in field order; a description is never echoed.

    Args:
        region: The stored region.
        entry: The region as the change leaves it.
        retired: Its new state.
        names: The names of the stored regions.

    Returns:
        tuple[str, ...]: Lines such as ``parent: none -> Americas``.

    Raises:
        None
    """
    lines = list(diff([("name", region.name, entry.name), ("code", region.code, entry.code),
                       ("parent", names.write(region.parent_id),
                        names.same(entry.parent))]))  # fmt: skip
    if region.description != entry.description:
        lines.append("description changed")
    return (*lines, *diff([("retired", region.retired, retired)]))


def changed_region(
    base: Region, entry: RegionEntry, retired: bool, tree: RegionTree, *, new: bool
) -> Region:
    """Return the region an edit asks for, once every check passes.

    A region that keeps its name, parent and state is not judged by its place
    again, so damaged data never blocks a change of another field.

    Args:
        base: The stored region, or the new one with its ID and owner.
        entry: The fields.
        retired: Its new state.
        tree: The stored regions.
        new: Whether the region is added.

    Returns:
        Region: The record to write.

    Raises:
        InventoryError: Every problem, by field (422).
    """
    names = RegionNames(tree)
    kept = not new and entry.parent == names.write(base.parent_id)
    problems = [] if kept else [("parent", w) for w in [names.problem(entry.parent)] if w]
    if why := name_problem(entry.name, None if new else base.name):
        problems.append(("name", why))
    if new and len(tree.regions) >= MAX_REGIONS:
        problems.append(("name", f"vakr holds at most {MAX_REGIONS} regions"))
    if problems:
        raise InventoryError("region", [Issue(*p) for p in problems])
    parent_id = base.parent_id if kept else names.read(entry.parent)
    if parent_id == base.id:
        raise InventoryError("region", [Issue("parent", "a region must not be inside itself")])
    region = replace(base, name=entry.name, code=entry.code, parent_id=parent_id,
                     description=entry.description, retired=retired)  # fmt: skip
    if new or _place(region) != _place(base):
        require_place(tree.having(region), region.id)
    return region


def _place(region: Region) -> tuple[str, RegionId | None, bool]:
    """Return what the rules of the tree judge.

    Args:
        region: The region.

    Returns:
        tuple[str, RegionId | None, bool]: Name, parent, and state.

    Raises:
        None
    """
    return region.name, region.parent_id, region.retired


def require_place(tree: RegionTree, region_id: RegionId) -> None:
    """Refuse a region whose place in the tree breaks a rule (E.41 #7, #8).

    Args:
        tree: Every region, as the change leaves them.
        region_id: The region that changes.

    Returns:
        None

    Raises:
        InventoryError: Every problem, at ``parent`` and ``name`` (422).
    """
    if problems := tree.problems(region_id):
        raise InventoryError("region", [Issue(field, why) for field, why in problems])


def file_warnings(
    uow: MetadataUnitOfWork, before: RegionTree, after: RegionTree, region_id: RegionId
) -> tuple[Issue, ...]:
    """Warn that ``inventory.toml`` may name places by a region's old name or path.

    Args:
        uow: The open unit of work.
        before: The regions before the change.
        after: The regions after it.
        region_id: The region that changed.

    Returns:
        tuple[Issue, ...]: One warning at ``name``, or none.

    Raises:
        StorageError: If the store cannot be read.
    """
    if before.names(region_id) == after.names(region_id):
        return ()
    inside = after.inside(region_id)
    places = [*(s.managed_by for s in all_sites(uow) if s.region_id in inside),
              *(r.managed_by for r in after.regions
                if r.id in inside and r.id != region_id)]  # fmt: skip
    filed = sum(owner.kind is ManagedByKind.FILE for owner in places)
    if not filed:
        return ()
    why = (f"{filed} site(s) and region(s) that inventory.toml manages are in this region; check "
           "how the file names it before the next `vakr inventory apply`")  # fmt: skip
    return (Issue("name", why),)


def stored_tree(uow: MetadataUnitOfWork) -> RegionTree:
    """Read every region as the unit of work sees it now.

    Args:
        uow: The open unit of work.

    Returns:
        RegionTree: The regions.

    Raises:
        StorageError: If the store fails or holds more than one list returns.
    """
    return RegionTree(all_regions(uow))


def store_region(
    uow: MetadataUnitOfWork, region: Region, new: Region, before: RegionTree,
    details: tuple[str, ...],
) -> RegionRecord:  # fmt: skip
    """Write a checked change, then judge it again by what is committed now (E.41 #7, #8).

    Args:
        uow: The open unit of work.
        region: The stored region.
        new: The change, with the version it is based on.
        before: The regions before the change.
        details: The change lines.

    Returns:
        RegionRecord: The stored region.

    Raises:
        InventoryError: Its place breaks a rule now (422).
        ConflictError: A stale version (409).
        RegionInUseError: It is retired while it holds something in use (409).
    """
    stored = uow.regions.update(new, writer=API_MANAGED)
    after = stored_tree(uow)
    if _place(stored) != _place(region):
        require_place(after, stored.id)
    record = region_record(uow, stored, after, details,
                           file_warnings(uow, before, after, stored.id))  # fmt: skip
    if stored.retired and not region.retired and (record.sites or record.regions):
        raise RegionInUseError(region.name, sites=record.sites, regions=record.regions)
    return record
