"""What a ``[[sites]]`` entry leaves, and whether it may (META-015, E.41).

Names and codes are compared as they will be once the file is applied, so two
sites may swap them. A name or a code of a site that is not in the file stays
that site's own, and so does a code that an import's row leaves out.

Dependencies:
    vakr.inventory.placing_match: Which stored site an entry means.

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
from vakr.inventory.placing_match import Scope, Spot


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
    holders, claimed = _code_holders(entries, spots), dict[object, str]()
    found = []
    for e in entries:
        now, site = spots[e.at].stored, spots[e.at].record
        keys = (site.id, (site.region_id, site.name))
        if first := [at for key in keys if (at := claimed.setdefault(key, e.at)) != e.at]:
            found.append(Issue(f"{e.at}.name", f"site name already used by {first[0]}"))
            continue
        if now is not None and (why := _owner_problem(now, scope)):
            found.append(Issue(f"{e.at}.{'uuid' if e.uuid else 'name'}", why))
        if why := name_problem(site.name, now.name if now else None):
            found.append(Issue(f"{e.at}.name", why))
        if (other := named.get((site.region_id, site.name))) is not None:
            found.append(Issue(f"{e.at}.name", _taken("name", other, tree, scope)))
        if site.code and (other := coded.get(fold_case(site.code))) is not None:
            found.append(Issue(f"{e.at}.code", _taken("code", other, tree, scope)))
        elif site.code and (at := holders[fold_case(site.code)]) != e.at:
            found.append(Issue(f"{e.at}.code", f"site code already used by {at}"))
    return found


def _code_holders(entries: Sequence[SiteEntry], spots: Mapping[str, Spot[Site]]) -> dict[str, str]:
    """Say which entry of the file each code belongs to.

    Args:
        entries: The entries.
        spots: The site of each entry.

    Returns:
        dict[str, str]: The location of the entry that keeps its stored code, else of
        the first one with it.

    Raises:
        None
    """
    holders: dict[str, str] = {}
    for keeps in (True, False):
        for e in entries:
            now, code = spots[e.at].stored, fold_case(spots[e.at].record.code or "")
            if code and (not keeps or (now is not None and fold_case(now.code or "") == code)):
                holders.setdefault(code, e.at)
    return holders


def _owner_problem(now: Site, scope: Scope) -> str | None:
    """Say why an entry may not be a stored site.

    Args:
        now: The site.
        scope: Who places it.

    Returns:
        str | None: The reason, or ``None``.

    Raises:
        None
    """
    if now.retired and now.managed_by.is_source:  # only the source restores its site
        where = now.managed_by.label
        return f"site {now.name!r} ({now.id}) is retired in {where}: restore it there"
    if now.retired:  # an import restores no site, also by its UUID (E.50 #12)
        return (f"site {now.name!r} ({now.id}) is retired: rename or restore it first "
                f"(`vakr site restore {now.id}`, or its page in the web UI)")  # fmt: skip
    if not scope.importing and now.managed_by != scope.owner:
        return f"site {now.name!r} ({now.id}) is {now.managed_by.words}; {CONF008}"
    return None


def _taken(field: str, other: Site, tree: RegionTree, scope: Scope) -> str:
    """Say which site outside the file has a name or a code, and how to free it.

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
            f"({other.id}, {other.managed_by.words}); {way}")  # fmt: skip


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
