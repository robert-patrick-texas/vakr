"""Write the regions and sites of a file, and look again at every place (E.41 #7, #8).

The records are written one by one, and a unique name or code applies to each
write. So two sites may swap their codes in one file only if the codes first
move out of the way: ``make_room`` does that for each key that one record of
the file gives up and another one takes. Such a record moves two versions on.

Dependencies:
    vakr.inventory.placing: Where each record is.
    vakr.inventory.writes: What it means when a place was retired meanwhile.

Safety:
    Writes only inside the caller's unit of work, so a name that was moved out
    of the way is never committed.

Example:
    >>> sorted(_keys(Region(RegionId(UUID(int=1)), "EMEA", API_MANAGED)).values())
    ['name']
"""

from collections.abc import Collection, Hashable
from dataclasses import replace
from typing import Any
from uuid import UUID

from vakr.domain.inventory import Site
from vakr.domain.ownership import ManagedBy
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import Region, fold_case
from vakr.inventory.errors import InventoryError, Issue
from vakr.inventory.model import DeviceEntry, RegionEntry, SiteEntry
from vakr.inventory.placing import Placed
from vakr.inventory.placing_match import Spot
from vakr.inventory.plan_model import InventoryPlan
from vakr.inventory.reads import all_regions
from vakr.inventory.writes import found, retired_meanwhile, retired_region
from vakr.ports.metadata import MetadataUnitOfWork


def _keys(record: Region | Site) -> dict[Hashable, str]:
    """List the unique keys of a record, as storage compares them.

    Args:
        record: A region or a site.

    Returns:
        dict[Hashable, str]: The field behind each key.

    Raises:
        None
    """
    if isinstance(record, Region):
        return {("region", record.parent_id, fold_case(record.name)): "name"}
    code: dict[Hashable, str] = {("code", fold_case(record.code)): "code"} if record.code else {}
    return {("site", record.region_id, record.name): "name"} | code


def make_room[R: (Region, Site)](
    uow: MetadataUnitOfWork, spots: dict[str, Spot[R]], written: Collection[str], writer: ManagedBy
) -> None:
    """Move each name and code out of the way that another record of the file takes.

    Args:
        uow: The open unit of work.
        spots: The regions or the sites; the moved ones then write the field again.
        written: The locations of the entries that the plan writes.
        writer: Who writes.

    Returns:
        None

    Raises:
        DomainError: From the repository.
    """
    ours = {at: spot for at, spot in spots.items() if at in written}
    wanted = {key for s in ours.values() for key in _keys(s.record)
              if s.stored is None or key not in _keys(s.stored)}  # fmt: skip
    for at, spot in ours.items():
        if spot.stored is None:
            continue
        left = {field for key, field in _keys(spot.stored).items() if key in wanted}
        if not left:
            continue
        aside = {"name": f"~{spot.record.id}", "code": None}
        repository: Any = uow.regions if isinstance(spot.record, Region) else uow.sites
        now = found(repository.get(spot.record.id), "record", spot.record.id)
        repository.update(replace(now, **{f: aside[f] for f in left}), writer=writer)
        again = {f: getattr(spot.record, f) for f in left}
        spots[at] = Spot(spot.stored, spot.record, {**spot.values, **again})


def store_spot(uow: MetadataUnitOfWork, spot: Spot[Region] | Spot[Site], writer: ManagedBy) -> UUID:
    """Create a placed region or site, or write the fields its entry sets.

    Args:
        uow: The open unit of work.
        spot: The region or the site.
        writer: Who writes.

    Returns:
        UUID: The record.

    Raises:
        DomainError: From the repository.
    """
    kind = "region" if isinstance(spot.record, Region) else "site"
    repository: Any = uow.regions if kind == "region" else uow.sites
    if spot.stored is None:
        return repository.add(spot.record).id
    now = found(repository.get(spot.record.id), kind, spot.record.id)
    return repository.update(replace(now, **spot.values), writer=writer).id


def require_open_places(uow: MetadataUnitOfWork, plan: InventoryPlan, placed: Placed) -> None:
    """Refuse a plan that left something in a place that changed meanwhile (E.37 #14, E.41 #7).

    Every place is read again after the writes, so it shows what another
    writer committed after the checks: a retired site or region, or a move.

    Args:
        uow: The unit of work, after the plan's writes and before its commit.
        plan: The plan just written.
        placed: The places the writes used.

    Returns:
        None

    Raises:
        InventoryError: At ``devices[n].site``, ``sites[n].region`` or ``regions[n].parent``
            for each; nothing is committed.
    """
    problems: list[Issue] = []
    entries = [c.entry for c in plan.changes]
    if any(isinstance(e, RegionEntry) for e in entries):
        tree = RegionTree(all_regions(uow))
        problems += [Issue(f"{e.at}.{key}", why) for e in entries if isinstance(e, RegionEntry)
                     for key, why in tree.problems(placed.regions[e.at].record.id)]  # fmt: skip
    for e in entries:
        if isinstance(e, SiteEntry):
            why, key = retired_region(uow, uow.sites.get(placed.sites[e.at].record.id)), "region"
        elif isinstance(e, DeviceEntry):
            why, key = retired_meanwhile(uow, placed.device_sites.get(e.at)), "site"
        else:
            continue
        problems += [Issue(f"{e.at}.{key}", why)] if why else []
    if problems:
        raise InventoryError(plan.source, problems)
