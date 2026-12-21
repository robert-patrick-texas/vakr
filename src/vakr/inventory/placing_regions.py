"""Where the ``[[regions]]`` of a file are once it is applied (META-014, E.41 #5 to #8).

A region names its parent in text, and that parent may be declared in the same
file, further down, or get its name there. So the entries are placed again and
again, each time among the regions as they are by then, until nothing changes.
A path gains one level in each round, so the depth of regions bounds the
rounds. A text that fits two regions in the end is refused.

Dependencies:
    vakr.domain.region_tree: The rules of the tree.
    vakr.inventory.places, placing_match: References, and which record an entry means.

Safety:
    Pure: no I/O.

Example:
    >>> from vakr.inventory.model import FILE_OWNER, RegionEntry
    >>> inner = RegionEntry("regions[0]", "Central", parent="Americas")
    >>> found = place_regions([inner, RegionEntry("regions[1]", "Americas")], RegionTree(()),
    ...                       Scope(FILE_OWNER))
    >>> found.tree.names(found.spots["regions[0]"].record.id), found.problems
    (('Americas', 'Central'), [])
"""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from vakr.domain.ids import RegionId, new_id
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import (
    MAX_REGION_DEPTH,
    MAX_REGIONS,
    Region,
    fold_case,
    name_problem,
)
from vakr.inventory.errors import Issue
from vakr.inventory.model import RegionEntry
from vakr.inventory.ownership import CONF008, NOT_WRITTEN
from vakr.inventory.places import RegionNames
from vakr.inventory.placing_match import Matcher, Scope, Spot

_ROUNDS = MAX_REGION_DEPTH + 2  # one for each level, and one that finds nothing to change


@dataclass(slots=True)
class PlacedRegions:
    """Every region once the file is applied.

    Attributes:
        tree: The stored regions with the file's over them.
        spots: The region of each entry, by its location.
        problems: Why the file can't be applied.
        parents: The parent each entry was last read to name.
    """

    tree: RegionTree
    spots: dict[str, Spot[Region]] = field(default_factory=dict)
    problems: list[Issue] = field(default_factory=list)
    parents: dict[str, RegionId | None] = field(default_factory=dict)

    def rebuild(self, stored: RegionTree) -> None:
        """Put the placed regions over the stored ones.

        Args:
            stored: The stored regions.

        Returns:
            None

        Raises:
            None
        """
        self.tree = RegionTree([*stored.regions, *(s.record for s in self.spots.values())])


def place_regions(entries: Sequence[RegionEntry], stored: RegionTree, scope: Scope
                  ) -> PlacedRegions:  # fmt: skip
    """Place every region entry and check the tree they make.

    Args:
        entries: The entries, in file order.
        stored: The stored regions.
        scope: Who places them.

    Returns:
        PlacedRegions: The tree, with every problem by location and key.

    Raises:
        None
    """
    found, match = PlacedRegions(stored), Matcher(entries, stored.regions, scope, fold_case)
    for entry in entries:  # a UUID says which region it is, wherever it is
        if entry.uuid is not None:
            _place(entry, None, match, scope, found, read=False)
    found.rebuild(stored)
    for _ in range(_ROUNDS):
        names, moved = RegionNames(found.tree), False
        for entry in entries:
            if names.problem(entry.parent) is None:
                parent = names.read(entry.parent)
                if entry.at not in found.parents or found.parents[entry.at] != parent:
                    _place(entry, parent, match, scope, found)
                    moved = True
        if not moved:
            break
        found.rebuild(stored)
    for entry in entries:  # the parent is unknown, retired, unclear, or in a loop
        if entry.at not in found.spots:
            _place(entry, None, match, scope, found, read=False)
    found.rebuild(stored)
    _check_parents(entries, found)
    _check_places(entries, match, scope, found)
    return found


def _place(entry: RegionEntry, parent_id: RegionId | None, match: Matcher[Region], scope: Scope,
           found: PlacedRegions, *, read: bool = True) -> None:  # fmt: skip
    """Give one entry its region.

    Args:
        entry: The entry.
        parent_id: The parent it names.
        match: Finds its stored region.
        scope: Who places it.
        found: Receives the region.
        read: Whether the parent was read; ``False`` leaves it open.

    Returns:
        None

    Raises:
        None
    """
    now, _ = match.find(entry, parent_id)
    values: dict[str, object] = {"name": entry.name, "code": entry.code, "parent_id": parent_id,
                                 "description": entry.description}  # fmt: skip
    if scope.importing:
        wrote = {"parent_id" if k == "parent" else k for k in entry.given}
        if now is not None and entry.uuid is None:
            wrote.discard("name")  # found by it; another spelling is not another name
        values = {k: v for k, v in values.items() if k in wrote}
    earlier = found.spots.get(entry.at)
    fresh = earlier.record.id if earlier and earlier.stored is None else new_id(RegionId)
    base = now or Region(RegionId(entry.uuid or fresh), entry.name, scope.owner)
    if values.get("parent_id") == base.id:
        values["parent_id"] = None  # ``_check_parents`` refuses it
    found.spots[entry.at] = Spot(now, replace(base, **values), values)
    if read:
        found.parents[entry.at] = parent_id


def _check_parents(entries: Sequence[RegionEntry], found: PlacedRegions) -> None:
    """Read every parent once more among all the regions there will be.

    Args:
        entries: The entries.
        found: The tree; receives the problems.

    Returns:
        None

    Raises:
        None
    """
    names = RegionNames(found.tree)
    for entry in entries:
        why = names.problem(entry.parent)
        if why is None and entry.parent:
            parent = names.read(entry.parent)
            if parent == found.spots[entry.at].record.id:
                why = "a region must not be inside itself"
            elif entry.at not in found.parents:
                why = f"the parents form a loop, or nest more than {MAX_REGION_DEPTH} levels deep"
            elif found.parents[entry.at] != parent:
                why = f"{entry.parent!r} depends on too many other parents; give a UUID"
        if why is not None:
            found.problems.append(Issue(f"{entry.at}.parent", why))


def _check_places(entries: Sequence[RegionEntry], match: Matcher[Region], scope: Scope,
                  found: PlacedRegions) -> None:  # fmt: skip
    """Check owners, names, and the place in the tree of every region that changes.

    Args:
        entries: The entries.
        match: Says which stored region an entry means.
        scope: Who places them.
        found: The tree; receives the problems.

    Returns:
        None

    Raises:
        None
    """
    claimed: dict[RegionId, str] = {}
    told: set[str] = set()
    for entry in entries:
        spot, at = found.spots[entry.at], entry.at
        if unclear := match.find(entry, found.parents.get(at))[1]:
            found.problems.append(Issue(f"{at}.name", unclear))
            continue
        now, region = spot.stored, spot.record
        if (first := claimed.setdefault(region.id, at)) != at:
            found.problems.append(Issue(f"{at}.name", f"names the same region as {first}"))
            continue
        if now is not None and (why := _owner_problem(entry, now, scope)):
            found.problems.append(Issue(f"{at}.{'uuid' if entry.uuid else 'name'}", why))
        if why := name_problem(region.name, now.name if now else None):
            found.problems.append(Issue(f"{at}.name", why))
        if now is None and len(found.tree.regions) > MAX_REGIONS:
            why = f"vakr holds at most {MAX_REGIONS} regions (E.41)"
            found.problems.append(Issue(f"{at}.name", why))
        if now is None or (now.name, now.parent_id) != (region.name, region.parent_id):
            for key, why in found.tree.problems(region.id):
                if why not in told:  # one chain that is too deep is one problem, not sixteen
                    found.problems.append(Issue(f"{at}.{key}", why))
                told.add(why)


def _owner_problem(entry: RegionEntry, now: Region, scope: Scope) -> str | None:
    """Say why an entry may not be a stored region.

    Args:
        entry: The entry.
        now: The region.
        scope: Who places it.

    Returns:
        str | None: The reason, or ``None``.

    Raises:
        None
    """
    if now.retired and (entry.uuid is None or not scope.importing):  # by UUID: E.50's gaps
        return (f"region {now.name!r} ({now.id}) has this name and is retired: rename or "
                "restore it")  # fmt: skip
    if not scope.importing and now.managed_by != scope.owner:
        return f"region {now.name!r} is {now.managed_by.words}; {CONF008}; {NOT_WRITTEN}"
    return None
