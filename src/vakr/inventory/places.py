"""Regions and sites as text in inventory: how a reference is written, and how it is read (E.41).

A site stores the ID of its region, and a device the ID of its site. Files,
edits, answers and change lines name them in text. ``RegionNames`` and
``SiteNames`` go both ways with one index each, and give a reference the one
form that ``inventory export`` writes, so two ways to name one place never look
like a change.

Dependencies:
    vakr.domain.references, region_tree: The rules of a reference.
    vakr.inventory.reads: The bounded reads of every region and site.

Safety:
    Read-only. A refusal names regions and sites only.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> with memory_uow_factory()() as uow:
    ...     load_region_names(uow).problem("Americas")
    "no region 'Americas'"
"""

from collections.abc import Iterable
from uuid import UUID

from vakr.domain.errors import ValidationError
from vakr.domain.ids import RegionId, SiteId
from vakr.domain.inventory import Site
from vakr.domain.references import Place, References, region_references, site_references
from vakr.domain.region_tree import RegionRef, RegionTree
from vakr.domain.regions import join_path
from vakr.inventory.reads import all_regions, all_sites
from vakr.ports.metadata import MetadataUnitOfWork


class Names[I: UUID]:
    """Every region, or every site, by the text that names it."""

    def __init__(self, refs: References[I]) -> None:
        """Keep the index.

        Args:
            refs: Every record, retired ones included.

        Returns:
            None

        Raises:
            None
        """
        self._refs = refs

    def read(self, text: str | None) -> I | None:
        """Return the record a reference names.

        Args:
            text: The reference, or ``None`` for no place.

        Returns:
            I | None: The record's ID.

        Raises:
            ValidationError: If it names no record in use, or more than one.
        """
        return None if text is None else self._refs.read(text)

    def write(self, key: I | None) -> str | None:
        """Return the text that names a stored record.

        Args:
            key: The record, or ``None``.

        Returns:
            str | None: Its name, else its code, its path, or its UUID.

        Raises:
            KeyError: If the record is not stored.
        """
        return None if key is None else self._refs.write(key)

    def knows(self, text: str) -> bool:
        """Tell whether a text fits any record, retired or not.

        Args:
            text: The reference.

        Returns:
            bool: ``False`` when no record fits it.

        Raises:
            None
        """
        return self._refs.knows(text)

    def problem(self, text: str | None, *, complete: bool = True) -> str | None:
        """Say why a reference can't be used.

        Args:
            text: The reference, or ``None``.
            complete: Whether every record is known. Without storage a text
                that fits none may name a stored one, so it is not judged.

        Returns:
            str | None: The reason, or ``None`` when it names one record in use.

        Raises:
            None
        """
        if text is None or (not complete and not self._refs.knows(text)):
            return None
        try:
            self._refs.read(text)
        except ValidationError as exc:
            return str(exc)
        return None

    def same(self, text: str | None) -> str | None:
        """Return a reference in the form ``write`` gives, to compare with a stored one.

        Args:
            text: The reference, or ``None``.

        Returns:
            str | None: The text ``write`` gives for that record; the text itself
            when it names none, which ``problem`` reports.

        Raises:
            None
        """
        return text if self.problem(text) else self.write(self.read(text))


class RegionNames(Names[RegionId]):
    """Every region by the text that names it."""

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
        super().__init__(region_references(tree))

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


class SiteNames(Names[SiteId]):
    """Every site by the text that names it."""

    def __init__(self, tree: RegionTree, sites: Iterable[Site]) -> None:
        """Index the sites.

        Args:
            tree: Every region.
            sites: Every site, retired ones included.

        Returns:
            None

        Raises:
            None
        """
        super().__init__(site_references(
            Place(s.id, s.name, s.code, site_path(tree, s), s.retired) for s in sites))  # fmt: skip


def site_path(tree: RegionTree, site: Site) -> tuple[str, ...]:
    """Return the names on the path of a site, its own last.

    Args:
        tree: Every region.
        site: The site.

    Returns:
        tuple[str, ...]: The names, the top region first.

    Raises:
        NotFoundError: If its region is not in the tree.
    """
    return (*tree.names(site.region_id), site.name)


def site_texts(uow: MetadataUnitOfWork, site: Site) -> tuple[str, ...]:
    """Return what a policy rule may call a site: its name, its code, and its path (POLICY-003).

    The regions are read one by one up the path, because a collector asks for
    one device at a time.

    Args:
        uow: The open unit of work.
        site: The site.

    Returns:
        tuple[str, ...]: The texts, each one once. A loop or a missing region ends the path.

    Raises:
        StorageError: If the store cannot be read.
    """
    path, above, key = [site.name], set(), site.region_id
    while key is not None and key not in above:
        above.add(key)
        region = uow.regions.get(key)
        if region is None:
            break
        path.insert(0, region.name)
        key = region.parent_id
    texts = (site.name, *((site.code,) if site.code else ()), join_path(path))
    return tuple(dict.fromkeys(texts))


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


def load_site_names(uow: MetadataUnitOfWork) -> SiteNames:
    """Read every site, with its regions, and index it.

    Args:
        uow: The open unit of work.

    Returns:
        SiteNames: The index.

    Raises:
        StorageError: If the store fails, or holds more than one list returns.
    """
    return SiteNames(RegionTree(all_regions(uow)), all_sites(uow))
