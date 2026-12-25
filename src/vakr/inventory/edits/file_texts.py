"""Warn when an edit by hand breaks a text that ``inventory.toml`` may use (META-010, E.41).

The file names a region or a site by its name, its code, or its path, and vakr
doesn't know which. An edit can break such a text in two ways: the record is
called something else now, or another record fits the text too. So each editor
hands over the places before and after its write, and every text that named a
record alone before must still do so. A text that does not is reported where
the file has something there: a device at the site, or a site or a region in
the region.

Dependencies:
    vakr.inventory.places: The names of every region and site.
    vakr.inventory.reads: The bounded read of every device.

Safety:
    Read-only; runs inside the editor's unit of work. One warning lists a
    bounded number of records.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> with memory_uow_factory()() as uow:
    ...     file_advice(uow, stored_snapshot(uow), "name")
    ()
"""

from collections import Counter
from collections.abc import Iterable
from uuid import UUID

from vakr.domain.enums import ManagedByKind
from vakr.domain.ownership import ManagedBy
from vakr.domain.plurals import counted
from vakr.domain.references import MAX_LISTED
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import join_path
from vakr.inventory.errors import Issue
from vakr.inventory.places import Names, RegionNames, SiteNames, site_path
from vakr.inventory.reads import all_devices, all_regions, all_sites
from vakr.inventory.snapshot import Snapshot
from vakr.ports.metadata import MetadataUnitOfWork


def stored_snapshot(uow: MetadataUnitOfWork) -> Snapshot:
    """Read every region and site as the unit of work sees them now.

    Args:
        uow: The open unit of work.

    Returns:
        Snapshot: The regions and the sites, without devices.

    Raises:
        StorageError: If the store fails, or holds more than one list returns.
    """
    return Snapshot(all_sites(uow), tree=RegionTree(all_regions(uow)))


def file_advice(uow: MetadataUnitOfWork, before: Snapshot, field: str) -> tuple[Issue, ...]:
    """Compare the texts that worked before an edit with what they mean now.

    Args:
        uow: The unit of work, after the edit's write.
        before: The regions and sites before it.
        field: The field that the edit changed, where the warning belongs.

    Returns:
        tuple[Issue, ...]: One warning, or none.

    Raises:
        StorageError: If the store cannot be read.
    """
    after = stored_snapshot(uow)
    tree = before.tree
    records = [(r.id, r.name, r.code, join_path(tree.names(r.id))) for r in tree.regions]
    regions = _broken(RegionNames(tree), RegionNames(after.tree), records)
    names = SiteNames(after.tree, after.sites)
    sites = _broken(SiteNames(tree, before.sites), names, [
        (s.id, s.name, s.code, join_path(site_path(tree, s))) for s in before.sites])  # fmt: skip
    if not regions and not sites:
        return ()
    inner = Counter(r.parent_id for r in after.tree.regions if _filed(r.managed_by))
    placed = Counter(s.region_id for s in after.sites if _filed(s.managed_by))
    devices = Counter(d.site_id for d in all_devices(uow) if _filed(d.managed_by)) if sites else {}
    lines = [
        _line(texts, "region", new, f"{counted(inner[key], 'region')} and "
              f"{counted(placed[key], 'site')}", "in it")
        for key, (texts, new) in regions.items() if inner[key] or placed[key]]  # fmt: skip
    lines += [_line(texts, "site", new, counted(devices[key], "device"), "there")
              for key, (texts, new) in sites.items() if devices[key]]  # fmt: skip
    if not lines:
        return ()
    rest = f"; and {len(lines) - MAX_LISTED} more" if len(lines) > MAX_LISTED else ""
    return (Issue(field, "before the next `vakr inventory apply`, check inventory.toml: "
                         + "; ".join(lines[:MAX_LISTED]) + rest),)  # fmt: skip


def _filed(owner: ManagedBy) -> bool:
    """Tell whether a file manages a record.

    Args:
        owner: The record's owner.

    Returns:
        bool: ``True`` for a file.

    Raises:
        None
    """
    return owner.kind is ManagedByKind.FILE


def _broken[I: UUID](
    before: Names[I], after: Names[I], records: Iterable[tuple[I, str, str | None, str]]
) -> dict[I, tuple[list[str], str]]:
    """Find the texts that named a record alone, and don't any more.

    Args:
        before: The names before the edit.
        after: The names after it.
        records: The ID, name, code, and path of each record, as they were.

    Returns:
        dict[I, tuple[list[str], str]]: The texts of each such record, and one that works now.

    Raises:
        None
    """
    found = {}
    for key, name, code, path in records:
        worked = [t for t in dict.fromkeys((name, code, path)) if t and _means(before, t, key)]
        if broken := [t for t in worked if not _means(after, t, key)]:
            found[key] = (broken, after.write(key) or "")
    return found


def _means[I: UUID](names: Names[I], text: str, key: I) -> bool:
    """Tell whether a text names one record and no other.

    Args:
        names: The index.
        text: The text.
        key: The record.

    Returns:
        bool: ``True`` when it does.

    Raises:
        None
    """
    return names.problem(text) is None and names.read(text) == key


def _line(texts: list[str], what: str, new: str, filed: str, where: str) -> str:
    """Word one record's part of the warning.

    Args:
        texts: The texts that don't work any more.
        what: ``region`` or ``site``.
        new: A text that works.
        filed: What the file has there.
        where: How to say "there".

    Returns:
        str: The words.

    Raises:
        None
    """
    said = " or ".join(repr(t) for t in texts)
    return f"{filed} of the file are {where}; in place of {said} for this {what}, write {new!r}"
