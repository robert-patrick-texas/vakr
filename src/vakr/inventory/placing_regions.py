"""Where the ``[[regions]]`` of a file are once it is applied (META-014, E.41 #5 to #8).

A region names its parent in text, and that parent may be declared in the same
file, further down. So the entries are placed level by level: each pass places
those whose parent is known by then. One pass more than the deepest allowed
level is enough; what is left has an unknown parent or is in a loop. Every
parent is then read once more among all regions, because a later entry can make
a name fit two.

An entry is the stored region that its ``uuid`` names, else the one with its
name in its parent. A region that only moved in the file has another parent
there. It is still the same region when the file names that name once, and one
region that it may change has it.

Dependencies:
    vakr.domain.region_tree: The rules of the tree.
    vakr.inventory.places: References to a region.

Safety:
    Pure: no I/O. Passes are bounded by the depth of regions (E.41).

Example:
    >>> from vakr.inventory.model import FILE_OWNER, RegionEntry
    >>> inner = RegionEntry("regions[0]", "Central", parent="Americas")
    >>> found = place_regions([inner, RegionEntry("regions[1]", "Americas")], RegionTree(()),
    ...                       Scope(FILE_OWNER))
    >>> found.tree.names(found.spots["regions[0]"].record.id), found.problems
    (('Americas', 'Central'), [])
"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from vakr.domain.ids import RegionId, new_id
from vakr.domain.ownership import ManagedBy
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import (
    MAX_REGION_DEPTH,
    MAX_REGIONS,
    Region,
    fold_case,
    name_problem,
)
from vakr.inventory.errors import Issue
from vakr.inventory.model import IMPORT_OWNER, RegionEntry
from vakr.inventory.ownership import CONF008
from vakr.inventory.places import RegionNames

NOT_WRITTEN = "if you wrote no such entry, put config_version = 3 at the top of the file"
"""An older file, or one with no version, declares each region that its sites name (E.41 #10)."""


@dataclass(frozen=True, slots=True)
class Scope:
    """Who places the entries, and how much is known.

    Attributes:
        owner: Owner of what the file creates: ``FILE_OWNER``, or ``IMPORT_OWNER``.
        complete: Whether storage was read. Without it a place that the file
            does not declare may be stored, so it is not judged.
    """

    owner: ManagedBy
    complete: bool = True

    @property
    def importing(self) -> bool:
        """Whether an import places them, which changes only the fields a row gives.

        Args:
            None

        Returns:
            bool: ``True`` for ``IMPORT_OWNER``.

        Raises:
            None
        """
        return self.owner == IMPORT_OWNER

    def may_change(self, owner: ManagedBy) -> bool:
        """Tell whether an entry without a UUID may mean a record by its name alone.

        Args:
            owner: The record's owner.

        Returns:
            bool: Any record for an import, which reports a conflict itself; a
            file's own for a file.

        Raises:
            None
        """
        return self.importing or owner == self.owner


@dataclass(frozen=True, slots=True)
class Spot[R]:
    """The record of one entry.

    Attributes:
        stored: The record as it is now, or ``None`` when the entry creates it.
        record: The record as the entry leaves it.
        values: The fields the entry sets.
    """

    stored: R | None
    record: R
    values: Mapping[str, object]


@dataclass(slots=True)
class PlacedRegions:
    """Every region once the file is applied.

    Attributes:
        tree: The stored regions with the file's over them.
        spots: The region of each entry, by its location.
        problems: Why the file can't be applied.
        warnings: Advice.
    """

    tree: RegionTree
    spots: dict[str, Spot[Region]] = field(default_factory=dict)
    problems: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)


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
    found, pending = PlacedRegions(stored), list(entries)
    once = Counter(fold_case(e.name) for e in entries)
    for _ in range(MAX_REGION_DEPTH + 1):
        names, later = RegionNames(found.tree), []
        for entry in pending:
            if names.problem(entry.parent):
                later.append(entry)
            else:
                _place(entry, names.read(entry.parent), stored, scope, found, once)
        _rebuild(found, stored)
        stuck, pending = len(later) == len(pending), later
        if stuck or not pending:
            break
    for entry in pending:  # the parent is unknown, retired, unclear, in a loop, or too deep
        _place(entry, None, stored, scope, found, once)
    _rebuild(found, stored)
    _check_parents(entries, pending, scope, found)
    _check_places(entries, scope, found)
    return found


def _rebuild(found: PlacedRegions, stored: RegionTree) -> None:
    """Put the placed regions over the stored ones.

    Args:
        found: The result so far.
        stored: The stored regions.

    Returns:
        None

    Raises:
        None
    """
    found.tree = RegionTree([*stored.regions, *(s.record for s in found.spots.values())])


def _place(entry: RegionEntry, parent_id: RegionId | None, stored: RegionTree, scope: Scope,
           found: PlacedRegions, once: Counter[str]) -> None:  # fmt: skip
    """Give one entry its region.

    Args:
        entry: The entry.
        parent_id: The parent it names.
        stored: The stored regions.
        scope: Who places it.
        found: Receives the region.
        once: How often the file names each name.

    Returns:
        None

    Raises:
        None
    """
    given = not scope.importing or "parent" in entry.given
    now = stored.find(RegionId(entry.uuid)) if entry.uuid else (
        stored.named(parent_id, entry.name) if given else None)  # fmt: skip
    if now is None and entry.uuid is None and once[fold_case(entry.name)] == 1:
        alike = [r for r in stored.regions if fold_case(r.name) == fold_case(entry.name)
                 and scope.may_change(r.managed_by)]  # fmt: skip
        now = alike[0] if len(alike) == 1 else None
        if len(alike) > 1 and not given:
            why = f"{len(alike)} stored regions have this name; give its parent or its uuid"
            found.problems.append(Issue(f"{entry.at}.name", why))
    values: dict[str, object] = {"name": entry.name, "code": entry.code, "parent_id": parent_id,
                                 "description": entry.description}  # fmt: skip
    if scope.importing:
        wrote = {"parent_id" if k == "parent" else k for k in entry.given}
        values = {k: v for k, v in values.items() if k in wrote}
    if now is not None and values.get("parent_id") == now.id:
        found.problems.append(Issue(f"{entry.at}.parent", "a region must not be inside itself"))
        values["parent_id"] = now.parent_id
    base = now or Region(RegionId(entry.uuid or new_id(RegionId)), entry.name, scope.owner)
    found.spots[entry.at] = Spot(now, replace(base, **values), values)


def _check_parents(entries: Sequence[RegionEntry], unplaced: Sequence[RegionEntry], scope: Scope,
                   found: PlacedRegions) -> None:  # fmt: skip
    """Read every parent again among all the regions there will be.

    Args:
        entries: The entries.
        unplaced: The entries whose parent no pass found.
        scope: Who places them.
        found: The tree; receives the problems.

    Returns:
        None

    Raises:
        None
    """
    names = RegionNames(found.tree)
    stuck = {e.at for e in unplaced}
    for entry in entries:
        why = names.problem(entry.parent, complete=scope.complete)
        if why is None and entry.parent is not None and names.problem(entry.parent) is None:
            if entry.at in stuck:
                why = f"the parents form a loop, or nest more than {MAX_REGION_DEPTH} levels deep"
            elif names.read(entry.parent) != found.spots[entry.at].record.parent_id:
                why = f"{entry.parent!r} names another region after this change; give a UUID"
        if why is not None:
            found.problems.append(Issue(f"{entry.at}.parent", why))


def _check_places(entries: Sequence[RegionEntry], scope: Scope, found: PlacedRegions) -> None:
    """Check owners, names, and the place in the tree of every region that changes.

    Args:
        entries: The entries.
        scope: Who places them.
        found: The tree; receives the problems and warnings.

    Returns:
        None

    Raises:
        None
    """
    claimed: dict[RegionId, str] = {}
    told: set[str] = set()
    for entry in entries:
        spot, at = found.spots[entry.at], entry.at
        now, region = spot.stored, spot.record
        if (first := claimed.setdefault(region.id, at)) != at:
            found.problems.append(Issue(f"{at}.name", f"names the same region as {first}"))
            continue
        if now is not None and not scope.importing and now.managed_by != scope.owner:
            key = "uuid" if entry.uuid else "name"
            why = f"region {now.name!r} is {now.managed_by}; {CONF008}; {NOT_WRITTEN}"
            found.problems.append(Issue(f"{at}.{key}", why))
        if why := name_problem(region.name, now.name if now else None):
            (found.problems if scope.complete else found.warnings).append(Issue(f"{at}.name", why))
        if now is None and len(found.tree.regions) > MAX_REGIONS:
            why = f"vakr holds at most {MAX_REGIONS} regions (E.41)"
            found.problems.append(Issue(f"{at}.name", why))
        if now is None or (now.name, now.parent_id) != (region.name, region.parent_id):
            for key, why in found.tree.problems(region.id):
                if why not in told:  # one chain that is too deep is one problem, not sixteen
                    found.problems.append(Issue(f"{at}.{key}", why))
                told.add(why)
