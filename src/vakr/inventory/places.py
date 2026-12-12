"""Regions as text in inventory: how a stored region is written, and how a reference is read (E.41).

A site stores the ID of its region. Files, edits, answers and change lines
name the region in text. ``RegionNames`` goes both ways with one index, and
gives a reference the one form that ``inventory export`` writes, so two ways
to name one region never look like a change.

Dependencies:
    vakr.domain.references, region_tree: The rules of a reference.
    vakr.inventory.reads: The bounded read of every region.

Safety:
    Read-only. A refusal names regions only.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> with memory_uow_factory()() as uow:
    ...     load_region_names(uow).problem("Americas")
    "no region 'Americas'"
"""

from vakr.domain.errors import ValidationError
from vakr.domain.ids import RegionId
from vakr.domain.references import region_references
from vakr.domain.region_tree import RegionRef, RegionTree
from vakr.inventory.reads import all_regions
from vakr.ports.metadata import MetadataUnitOfWork


class RegionNames:
    """Every stored region by the text that names it."""

    def __init__(self, tree: RegionTree) -> None:
        """Index the regions.

        Args:
            tree: Every region, retired ones included.

        Returns:
            None

        Raises:
            None
        """
        self._tree = tree
        self._refs = region_references(tree)

    def read(self, text: str | None) -> RegionId | None:
        """Return the region a reference names.

        Args:
            text: The reference, or ``None`` for no region.

        Returns:
            RegionId | None: The region's ID.

        Raises:
            ValidationError: If it names no region in use, or more than one.
        """
        return None if text is None else self._refs.read(text)

    def write(self, region_id: RegionId | None) -> str | None:
        """Return the text that names a stored region.

        Args:
            region_id: The region, or ``None``.

        Returns:
            str | None: Its name, else its code, its path, or its UUID.

        Raises:
            KeyError: If the region is not stored.
        """
        return None if region_id is None else self._refs.write(region_id)

    def ref(self, region_id: RegionId | None) -> RegionRef | None:
        """Return how an answer names a stored region (META-014).

        Args:
            region_id: The region, or ``None``.

        Returns:
            RegionRef | None: Its ID, name and path, if there is one.

        Raises:
            None
        """
        return self._tree.ref(region_id)

    def problem(self, text: str | None) -> str | None:
        """Say why a reference can't be used.

        Args:
            text: The reference, or ``None``.

        Returns:
            str | None: The reason, or ``None`` when it names one region in use.

        Raises:
            None
        """
        try:
            self.read(text)
        except ValidationError as exc:
            return str(exc)
        return None

    def same(self, text: str | None) -> str | None:
        """Return a reference in the form ``write`` gives, to compare with a stored one.

        Args:
            text: The reference, or ``None``.

        Returns:
            str | None: The text ``write`` gives for that region; the text itself
            when it names none, which ``problem`` reports.

        Raises:
            None
        """
        return text if self.problem(text) else self.write(self.read(text))


def load_region_names(uow: MetadataUnitOfWork) -> RegionNames:
    """Read every region and index it.

    Args:
        uow: The open unit of work.

    Returns:
        RegionNames: The index.

    Raises:
        StorageError: If the store fails, or holds more regions than one list returns.
    """
    return RegionNames(RegionTree(all_regions(uow)))
