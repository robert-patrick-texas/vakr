"""Every region as one tree: paths, inner regions, and the rules of a change (META-014, E.41).

``RegionTree`` is built from every region, retired ones included, and never
changes. A writer checks a change on the tree as the change leaves it:
``tree.having(region).problems(region.id)`` for one edit, or a tree of the
stored regions and a file's regions together for a file. ``problems`` covers
loops, the depth of everything inside a moved region, a retired parent, and a
name that its parent already holds.

Stored data may be damaged: a loop, a missing parent, or regions nested past
the limit. Every walk visits a region once, so each one ends, and ``problems``
names the loop so that a person can repair it.

Dependencies:
    vakr.domain.regions: The record, its bounds, and how names compare.

Safety:
    Pure. A walk is bounded by the number of regions, which is bounded where
    they are read and added (``MAX_REGIONS``).

Example:
    >>> from vakr.domain.ids import new_id
    >>> from vakr.domain.ownership import API_MANAGED
    >>> top = Region(new_id(RegionId), "Americas", API_MANAGED)
    >>> inner = Region(new_id(RegionId), "Central", API_MANAGED, parent_id=top.id)
    >>> tree = RegionTree([top, inner])
    >>> join_path(tree.names(inner.id)), len(tree.inside(top.id))
    ('Americas > Central', 2)
"""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from vakr.domain.errors import NotFoundError
from vakr.domain.ids import RegionId
from vakr.domain.regions import MAX_REGION_DEPTH, Region, fold_case, join_path, loop_reason

type Problem = tuple[str, str]
"""What is wrong with a region: the field as a person names it, and the reason."""


@dataclass(frozen=True, slots=True)
class RegionRef:
    """A region as other records name it: enough to show, to link and to group by.

    Attributes:
        id: Its UUID.
        name: Its own name, which other regions may share.
        path: The names from the top region down, such as ``Americas > Central``.
    """

    id: RegionId
    name: str
    path: str


class RegionTree:
    """Every region, retired ones included, by ID and by parent."""

    def __init__(self, regions: Iterable[Region]) -> None:
        """Index the regions.

        Args:
            regions: Every region; the last one given with an ID counts.

        Returns:
            None

        Raises:
            None
        """
        self._regions = {r.id: r for r in regions}
        self._children: dict[RegionId | None, list[Region]] = defaultdict(list)
        self._named: dict[tuple[RegionId | None, str], list[Region]] = defaultdict(list)
        self._refs: dict[RegionId, RegionRef] = {}  # each is worked out once, when asked for
        for region in self._regions.values():
            self._children[region.parent_id].append(region)
            self._named[region.parent_id, fold_case(region.name)].append(region)

    @property
    def regions(self) -> tuple[Region, ...]:
        """The regions, in the order they were given.

        Args:
            None

        Returns:
            tuple[Region, ...]: Them, retired ones included.

        Raises:
            None
        """
        return tuple(self._regions.values())

    def find(self, region_id: RegionId) -> Region | None:
        """Return a region by its ID.

        Args:
            region_id: The region.

        Returns:
            Region | None: The record, if there is one.

        Raises:
            None
        """
        return self._regions.get(region_id)

    def named(self, parent_id: RegionId | None, name: str) -> Region | None:
        """Return the region that holds a name in a parent, retired or not.

        Args:
            parent_id: The parent, or ``None`` for the top.
            name: The name, compared without regard to case.

        Returns:
            Region | None: The record, if there is one.

        Raises:
            None
        """
        return next(iter(self._named.get((parent_id, fold_case(name)), ())), None)

    def having(self, region: Region) -> RegionTree:
        """Return the tree as a change leaves it.

        Args:
            region: A new region, or an existing one with its new fields.

        Returns:
            RegionTree: A new tree; this one stays as it is.

        Raises:
            None
        """
        return RegionTree([*self._regions.values(), region])

    def path(self, region_id: RegionId) -> tuple[Region, ...]:
        """Return the regions around a region, the top one first, and itself last.

        Args:
            region_id: The region.

        Returns:
            tuple[Region, ...]: At least the region itself. A loop or a missing
            parent ends the path.

        Raises:
            NotFoundError: If there is no such region.
        """
        walk, _ = self._walk_up(region_id)
        return tuple(reversed(walk))

    def names(self, region_id: RegionId | None) -> tuple[str, ...]:
        """Return the names on the path of a region.

        Args:
            region_id: The region, or ``None`` for a place in no region.

        Returns:
            tuple[str, ...]: The names, the top one first; empty for ``None``.

        Raises:
            NotFoundError: If there is no such region.
        """
        return () if region_id is None else tuple(r.name for r in self.path(region_id))

    def ref(self, region_id: RegionId | None) -> RegionRef | None:
        """Return how other records name a region.

        Args:
            region_id: The region, or ``None`` for a place in no region.

        Returns:
            RegionRef | None: Its ID, name and path; ``None`` for no region, or for
            one that the tree does not hold.

        Raises:
            None
        """
        region = self._regions.get(region_id) if region_id else None
        if region is None:
            return None
        if region.id not in self._refs:
            path = join_path(self.names(region.id))
            self._refs[region.id] = RegionRef(region.id, region.name, path)
        return self._refs[region.id]

    def inside(self, region_id: RegionId) -> frozenset[RegionId]:
        """Return a region and every region inside it, at every level.

        Args:
            region_id: The region.

        Returns:
            frozenset[RegionId]: Their IDs, retired ones included.

        Raises:
            NotFoundError: If there is no such region.
        """
        return frozenset(r.id for level in self._levels(region_id) for r in level)

    def problems(self, region_id: RegionId) -> tuple[Problem, ...]:
        """Check the place of a region in the tree as it now is (E.41 #7, #8).

        Args:
            region_id: The region that changes.

        Returns:
            tuple[Problem, ...]: Every problem, ``parent`` before ``name``.

        Raises:
            NotFoundError: If there is no such region.
        """
        region = self._get(region_id)
        walk, repeated = self._walk_up(region_id)
        found: list[Problem] = []
        if repeated is not None:
            found.append(("parent", loop_reason(r.name for r in reversed([*walk, repeated]))))
        elif (depth := len(walk) - 1 + len(self._levels(region_id))) > MAX_REGION_DEPTH:
            why = f"regions nest at most {MAX_REGION_DEPTH} levels deep; this makes {depth}"
            found.append(("parent", why))
        if len(walk) > 1 and walk[1].retired and not region.retired:
            found.append(("parent", f"region {join_path(self.names(walk[1].id))} is retired: "
                                    "restore it first"))  # fmt: skip
        for other in self._named[region.parent_id, fold_case(region.name)]:
            if other.id != region.id:
                state = ", retired: restore it instead" if other.retired else ""
                where = join_path(self.names(other.id))
                found.append(("name", f"{region.name!r} is already region {where}{state}"))
                break
        return tuple(found)

    def _get(self, region_id: RegionId) -> Region:
        """Return a region.

        Args:
            region_id: The region.

        Returns:
            Region: The record.

        Raises:
            NotFoundError: If there is no such region.
        """
        region = self._regions.get(region_id)
        if region is None:
            raise NotFoundError("region", region_id)
        return region

    def _walk_up(self, region_id: RegionId) -> tuple[list[Region], Region | None]:
        """Walk from a region to the top, visiting each region once.

        Args:
            region_id: Where the walk starts.

        Returns:
            tuple[list[Region], Region | None]: The regions, the start first, and
            the region the walk met twice when the parents form a loop.

        Raises:
            NotFoundError: If there is no such region.
        """
        region: Region | None = self._get(region_id)
        walk: dict[RegionId, Region] = {}
        while region is not None and region.id not in walk:
            walk[region.id] = region
            region = self._regions.get(region.parent_id) if region.parent_id else None
        return list(walk.values()), region

    def _levels(self, region_id: RegionId) -> list[list[Region]]:
        """Return a region and the regions inside it, level by level, each region once.

        Args:
            region_id: The region.

        Returns:
            list[list[Region]]: The region alone, then the regions in it, and so on.

        Raises:
            NotFoundError: If there is no such region.
        """
        level = [self._get(region_id)]
        seen, levels = {region_id}, []
        while level:
            levels.append(level)
            level = [c for r in level for c in self._children.get(r.id, ()) if c.id not in seen]
            seen.update(c.id for c in level)
        return levels
