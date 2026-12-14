"""Where regions are stored: the repository port (META-014, E.41).

Regions follow the rules of every inventory repository
(``vakr.ports.metadata.repository``), with one difference: the natural key is
the parent and the name together. The name compares without regard to the case
of the letters A to Z (``vakr.domain.regions.fold_case``), and a retired
region keeps its name. So ``add`` and ``update`` raise ``DuplicateError`` for
a name its parent already holds, and there is no ``get_by_name``: a name alone
may mean several regions, and ``vakr.domain.references`` reads it.

A repository checks one record: its name, and that its parent exists. Loops,
the depth, and retired parents need every region, so a writer checks them with
``vakr.domain.region_tree`` in the same unit of work (E.41 #7).

Dependencies:
    vakr.domain: The record and its ID.
    vakr.ports.metadata.base, filters: The generic protocol and the empty filter.

Safety:
    Nothing is hard-deleted: ``retired`` is the soft delete (META-009).

Example:
    >>> sorted(n for n in dir(RegionRepository) if not n.startswith("_"))
    ['add', 'get', 'list_page', 'transfer_owner', 'update']
"""

from typing import Protocol

from vakr.domain.ids import RegionId
from vakr.domain.regions import Region
from vakr.ports.metadata.base import EntityRepository, HandedOver
from vakr.ports.metadata.filters import NoFilter


class RegionRepository(EntityRepository[Region, RegionId, NoFilter],
                       HandedOver[Region, RegionId], Protocol):  # fmt: skip
    """Regions, listed by ``(name, id)``. Fixed fields: ``id``, ``managed_by``."""


class RegionRepositories(Protocol):
    """The region part of a metadata unit of work."""

    @property
    def regions(self) -> RegionRepository:
        """Regions in this unit of work.

        Args:
            None

        Returns:
            RegionRepository: The repository.

        Raises:
            None
        """
        ...
