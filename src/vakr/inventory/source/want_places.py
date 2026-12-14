"""The regions and sites that vakr should hold (META-016, blueprint E.43).

hirdir decides a region's name, code and place, and a site's name, code, region
and time zone. vakr keeps its own description and tags. Locations are not here:
vakr ignores them (ADR-037, decision 2).

Dependencies:
    vakr.lifecycle.configmerge: ``known_zone``, whether this host knows a time zone.
    vakr.inventory.source.draft, fits, propose, twins: The plan in the making, first
        matches, and records of the bundle that can't all be in vakr.

Safety:
    Pure, but for the host's list of time zones.

Example:
    >>> first = SourceRegion("r1", None, "Americas")
    >>> last = SourceRegion("r2", None, "Central", parent_id="r1")
    >>> [r.name for r in parents_first([last, first])]
    ['Americas', 'Central']
"""

from collections.abc import Iterable, Mapping
from uuid import UUID

from vakr.domain.ids import RegionId, SiteId, new_id
from vakr.domain.inventory import Site
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import Region, fold_case, join_path
from vakr.domain.source import HIRDIR
from vakr.inventory.source.draft import Draft
from vakr.inventory.source.fits import regions_that_fit, sites_that_fit
from vakr.inventory.source.pairs import region_pairs, site_pairs
from vakr.inventory.source.propose import ask
from vakr.inventory.source.records import SourceRegion, SourceSite
from vakr.inventory.source.settle import settle
from vakr.inventory.source.status import RETIRED, odd
from vakr.inventory.source.stored import by_hid
from vakr.inventory.source.twins import twins
from vakr.lifecycle.configmerge import known_zone


def parents_first(regions: Iterable[SourceRegion]) -> list[SourceRegion]:
    """Order regions so that each one comes after the region that it is in.

    Args:
        regions: The regions of a bundle, which hold no loop.

    Returns:
        list[SourceRegion]: The same regions; in the bundle's order within a level.

    Raises:
        None
    """
    listed = list(regions)
    parents = {r.id: r.parent_id for r in listed}

    def depth(region: SourceRegion) -> int:
        """Count the regions around one.

        Args:
            region: The region.

        Returns:
            int: 0 at the top.

        Raises:
            None
        """
        found, above = 0, region.parent_id
        while above is not None:
            found, above = found + 1, parents.get(above)
        return found

    return sorted(listed, key=depth)


def _look_up[P: (SourceRegion, SourceSite)](
    draft: Draft, kind: str, here: list[P], known: Mapping[UUID, Region | Site]
) -> list[P]:
    """Speak of the places that vakr has by their key, and list those to compare with its own.

    Args:
        draft: The plan in the making.
        kind: ``region`` or ``site``.
        here: The places of the bundle.
        known: vakr's records by their key in hirdir.

    Returns:
        list[P]: The new ones, but for those that a person called new (E.43 #10).

    Raises:
        None
    """
    for one in here:
        if (now := known.get(UUID(one.id))) is not None:
            draft.speak_of(kind, one.id, now)
        elif odd(kind, one.record_status) is None:
            draft.matches.new[one.id] = kind
    asked = draft.matches.to_compare(kind, draft.terms.fresh)
    return [one for one in here if one.id in asked]


def want_regions(draft: Draft) -> None:
    """Work out the regions.

    Args:
        draft: The plan in the making.

    Returns:
        None

    Raises:
        None
    """
    known, matches = by_hid(draft.stored.regions.values()), draft.matches
    here = [one for one in parents_first(draft.bundle.regions) if one.record_status != RETIRED]
    same = twins("region", [(one.id, "name", (one.parent_id, fold_case(one.name)), one.name)
                            for one in here])  # fmt: skip
    for one in here:
        matches.paths[one.id] = (*matches.paths.get(one.parent_id or "", ()), one.name)
    asked = _look_up(draft, "region", here, known)
    matches.compare("region", regions_that_fit(
        {one.id: matches.paths[one.id] for one in asked},
        RegionTree(draft.stored.regions.values()), draft.free("region")))  # fmt: skip
    for one in here:
        now = known.get(UUID(one.id))
        parent = draft.place("region", one.parent_id)
        why = odd("region", one.record_status)
        why = f"{why}, so nothing changes" if why else same.get(one.id)
        if why is None and (fits := matches.fits["region"].get(one.id)):
            ask(draft, "region", one,
                region_pairs(draft, one, draft.stored.regions[next(iter(fits))]))  # fmt: skip
            continue
        if why is None and one.parent_id is not None and parent is None:
            why = "the region that it is in waits, or has ended"
        if why is not None:
            draft.wait("region", one.id, one.name, why)
            continue
        base = now or Region(new_id(RegionId), one.id, HIRDIR)  # `want` checks the name
        fields: dict[str, object] = {"name": one.name, "hid": UUID(one.id), "retired": False}
        if "code" in one.given:
            fields["code"] = one.code
        fields["parent_id"] = parent if "parent_id" in one.given else _open(draft, base.parent_id)
        draft.want("region", one.id, one.name, base, fields)
    settle(draft, "region")


def want_sites(draft: Draft) -> None:
    """Work out the sites.

    Args:
        draft: The plan in the making, its regions settled.

    Returns:
        None

    Raises:
        None
    """
    known, matches = by_hid(draft.stored.sites.values()), draft.matches
    here = [one for one in draft.bundle.sites if one.record_status != RETIRED]
    same = twins("site", [(one.id, "name", (one.region_id, one.name), one.name) for one in here])
    asked = _look_up(draft, "site", here, known)
    matches.compare("site", sites_that_fit(asked, draft.free("site")))
    for one in here:
        now, region = known.get(UUID(one.id)), draft.place("region", one.region_id)
        why = odd("site", one.record_status)
        why = f"{why}, so nothing changes" if why else same.get(one.id)
        if why is None and (fits := matches.fits["site"].get(one.id)):
            ask(draft, "site", one, site_pairs(draft, one, draft.stored.sites[next(iter(fits))]))
            continue
        if why is None and one.region_id is not None and region is None:
            why = "its region waits, or has ended"
        if why is not None:
            draft.wait("site", one.id, one.name, why)
            continue
        base = now or Site(new_id(SiteId), one.id, None, HIRDIR)
        fields: dict[str, object] = {
            "name": one.name, "code": one.code, "hid": UUID(one.id), "retired": False,
            "region_id": region if "region_id" in one.given else _open(draft, base.region_id),
            **_zone(draft, one),
        }  # fmt: skip
        draft.want("site", one.id, one.name, base, fields)
    settle(draft, "site")


def _open(draft: Draft, key: RegionId | None) -> RegionId | None:
    """Keep the region that a record is in, where the bundle leaves it out.

    Args:
        draft: The plan in the making.
        key: The stored region.

    Returns:
        RegionId | None: The same; ``None`` for a retired one, which may hold nothing in
        use (E.41 #8).

    Raises:
        None
    """
    region = draft.final("region").get(key) if key is not None else None
    return None if region is None or region.retired else key


def _zone(draft: Draft, site: SourceSite) -> dict[str, object]:
    """Return a site's time zone as a field, if hirdir gives one that this host knows.

    Args:
        draft: The plan in the making; gets a note about an unknown zone.
        site: The site in hirdir.

    Returns:
        dict[str, object]: The field, or nothing: vakr keeps the zone that it has (E.43 #4).

    Raises:
        None
    """
    if site.time_zone is None:
        return {}
    if not known_zone(site.time_zone):
        draft.note("site", site.name, "this host doesn't know its time zone; vakr's stays")
        return {}
    return {"time_zone": site.time_zone}


def region_path(draft: Draft, key: UUID | None) -> str | None:
    """Write where a site or a region is, as the plan would leave it.

    Args:
        draft: The plan in the making.
        key: The region, or ``None``.

    Returns:
        str | None: Such as ``Americas > Central``; ``None`` for no region.

    Raises:
        None
    """
    regions, names = draft.final("region"), []
    while key is not None and key in regions and len(names) <= len(regions):
        names.insert(0, regions[key].name)
        key = regions[key].parent_id
    return join_path(names) if names else None
