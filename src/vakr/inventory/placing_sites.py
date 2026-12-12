"""Which stored site a ``[[sites]]`` entry means, and what it may change (META-015, E.41).

A site is the stored one that its ``uuid`` names, else the one with its name in
its region. A site that only changed its region in the file is still the same
site when the file names that name once, and one site that it may change has it.
Two stored sites of one name are told apart by the region or the UUID.

Dependencies:
    vakr.inventory.placing_regions: The scope, and the record of one entry.

Safety:
    Pure: no I/O.

Example:
    >>> from vakr.domain.ownership import API_MANAGED
    >>> a, b = (Site(new_id(SiteId), "lab", None, API_MANAGED) for _ in range(2))
    >>> shared_name(a, [a, b], RegionTree(())).startswith("another site has this name too (lab)")
    True
"""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import replace

from vakr.domain.ids import RegionId, SiteId, new_id
from vakr.domain.inventory import Site
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import fold_case, join_path, name_problem
from vakr.inventory.errors import Issue
from vakr.inventory.model import SiteEntry
from vakr.inventory.ownership import CONF008
from vakr.inventory.places import site_path
from vakr.inventory.placing_regions import Scope, Spot


def find_site(entry: SiteEntry, region_id: RegionId | None, by_name: dict[str, list[Site]],
          scope: Scope, once: bool) -> tuple[Site | None, str | None]:  # fmt: skip
    """Find the stored site an entry without a UUID means.

    Args:
        entry: The entry.
        region_id: The region it names.
        by_name: The stored sites by name.
        scope: Who places it.
        once: Whether the file names this name once.

    Returns:
        tuple[Site | None, str | None]: The site (``None``: a new one), and why
        the entry does not say which.

    Raises:
        None
    """
    alike = by_name.get(entry.name, [])
    given = not scope.importing or "region" in entry.given
    here = [s for s in alike if given and s.region_id == region_id]
    if here:
        return here[0], None
    if not once:
        return None, None
    alike = [s for s in alike if scope.may_change(s.managed_by)]
    if len(alike) > 1 and not given:
        return None, f"{len(alike)} stored sites have this name; give its region or its uuid"
    return (alike[0] if len(alike) == 1 else None), None


def place_site(entry: SiteEntry, region_id: RegionId | None, now: Site | None, scope: Scope
                ) -> Spot[Site]:  # fmt: skip
    """Build the record an entry leaves.

    Args:
        entry: The entry.
        region_id: The region it names.
        now: The stored site, if any.
        scope: Who places it.

    Returns:
        Spot[Site]: The stored and the new record.

    Raises:
        None
    """
    values: dict[str, object] = {
        "name": entry.name, "code": entry.code, "region_id": region_id,
        "time_zone": entry.time_zone, "description": entry.description,
    }  # fmt: skip
    if scope.importing:
        wrote = {"region_id" if k == "region" else k for k in entry.given}
        values = {k: v for k, v in values.items() if k in wrote}
    base = now or Site(SiteId(entry.uuid or new_id(SiteId)), entry.name, None, scope.owner)
    return Spot(now, replace(base, **values), values)


def check_sites(
    entries: Sequence[SiteEntry], spots: Mapping[str, Spot[Site]], final: Sequence[Site],
    tree: RegionTree, scope: Scope,
) -> list[Issue]:  # fmt: skip
    """Check the owner, the name, and the code of every placed site.

    Names and codes are compared as they will be once the file is applied, so
    two sites may swap them. A key of a site outside the file stays its own.

    Args:
        entries: The entries that say which site they mean.
        spots: The site of each entry.
        final: Every site there will be.
        tree: Every region there will be.
        scope: Who places them.

    Returns:
        list[Issue]: The problems, in file order.

    Raises:
        None
    """
    ours = {spots[e.at].record.id for e in entries}
    named = {(s.region_id, s.name): s for s in final if s.id not in ours}
    coded = {fold_case(s.code): s for s in final if s.code and s.id not in ours}
    claimed: dict[object, str] = {}
    found = []
    for e in entries:
        now, site = spots[e.at].stored, spots[e.at].record
        keys = (site.id, (site.region_id, site.name))
        if first := [at for key in keys if (at := claimed.setdefault(key, e.at)) != e.at]:
            found.append(Issue(f"{e.at}.name", f"site name already used by {first[0]}"))
            continue
        if now is not None and not scope.importing and now.managed_by != scope.owner:
            why = f"site {now.id} is {now.managed_by}; {CONF008}"
            found.append(Issue(f"{e.at}.{'uuid' if e.uuid else 'name'}", why))
        if scope.complete and (why := name_problem(site.name, now.name if now else None)):
            found.append(Issue(f"{e.at}.name", why))
        if (other := named.get((site.region_id, site.name))) is not None:
            found.append(Issue(f"{e.at}.name", _taken("name", other, tree, scope)))
        if site.code and (other := coded.get(fold_case(site.code))) is not None:
            found.append(Issue(f"{e.at}.code", _taken("code", other, tree, scope)))
    return found


def _taken(field: str, other: Site, tree: RegionTree, scope: Scope) -> str:
    """Say which site has a name or a code, and how to free it.

    Args:
        field: ``name`` or ``code``.
        other: The site that has it.
        tree: Every region.
        scope: Who wants it.

    Returns:
        str: The reason, with the way out.

    Raises:
        None
    """
    path = join_path(site_path(tree, other))
    if other.managed_by == scope.owner and not scope.importing:
        way = (f"to rename that site, give this entry its uuid; to free the {field}, put that "
               f"site back in the file without it")  # fmt: skip
    else:
        way = f"change the {field} of that site first"
    return (f"{getattr(other, field)!r} is already the {field} of site {path} "
            f"({other.id}, {other.managed_by}); {way}")  # fmt: skip


def shared_names(sites: dict[str, Spot[Site]], final: list[Site], tree: RegionTree
                  ) -> list[Issue]:  # fmt: skip
    """Warn about a new name that another site has: a policy rule by that name matches both.

    Args:
        sites: The site of each entry.
        final: Every site there will be.
        tree: Every region there will be.

    Returns:
        list[Issue]: One warning for each such entry, at its name.

    Raises:
        None
    """
    by_name: dict[str, list[Site]] = defaultdict(list)
    for site in final:
        by_name[site.name].append(site)
    return [Issue(f"{at}.name", why) for at, spot in sites.items()
            if (spot.stored is None or spot.stored.name != spot.record.name)
            and (why := shared_name(spot.record, by_name[spot.record.name], tree))]  # fmt: skip


def shared_name(site: Site, alike: list[Site], tree: RegionTree) -> str | None:
    """Say which other site has a site's name, and what that means for a policy (POLICY-003).

    Args:
        site: The site.
        alike: Sites of that name.
        tree: Every region.

    Returns:
        str | None: The warning, or ``None`` when the name is the site's alone.

    Raises:
        None
    """
    others = [s for s in alike if s.id != site.id and not s.retired]
    if not others:
        return None
    path = join_path(site_path(tree, others[0]))
    return (f"another site has this name too ({path}): a policy rule for {site.name!r} matches "
            "both, and a device or a file must name one by its path or code")  # fmt: skip
