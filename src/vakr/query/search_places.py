"""Global search over regions and sites (12.1, META-014, META-015).

Both match by name or code, and by path when the text holds ``>``, such as
``Americas > Cen``; spaces around the ``>`` don't count. Without one, the path
is not compared: a region's name would match everything inside the region, and
push the region itself out of a short list of hits.

A hit's ``detail`` is the path of the region around the record, so two sites of
one name read differently.

Dependencies:
    vakr.domain.region_tree, regions: How a path is written.
    vakr.query.catalog_index, catalog_views: The index and the hits.

Safety:
    Pure, and bounded by the index; the text is a plain substring (SEC-019).

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> from vakr.query.catalog_index import IndexCache
    >>> find_places(IndexCache(memory_uow_factory()).get(), "dallas")
    ([], [])
"""

from collections.abc import Iterable

from vakr.domain.ids import RegionId
from vakr.domain.inventory import Site
from vakr.domain.regions import PATH_SEPARATOR, Region, join_path
from vakr.logic.natural import natural_key
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_views import SearchHit, SearchKind

type _Place = tuple[Region | Site, RegionId | None]
"""A record, and the region it is directly inside."""


def find_places(index: CatalogIndex, needle: str) -> tuple[list[SearchHit], list[SearchHit]]:
    """Match regions and sites by name, code, or path.

    Args:
        index: The inventory.
        needle: Case-folded text, not empty.

    Returns:
        tuple: Region hits and site hits, each in natural order of name, then of path.

    Raises:
        None
    """
    regions = ((r, r.parent_id) for r in index.regions.regions)
    sites = ((s, s.region_id) for s in index.sites.values())
    return (_hits(index, SearchKind.REGION, regions, needle),
            _hits(index, SearchKind.SITE, sites, needle))  # fmt: skip


def _hits(
    index: CatalogIndex, kind: SearchKind, places: Iterable[_Place], needle: str
) -> list[SearchHit]:
    """Match records of one kind.

    Args:
        index: The inventory.
        kind: What the records are.
        places: The records.
        needle: Case-folded text, not empty.

    Returns:
        list[SearchHit]: Hits in natural order of name, then of path.

    Raises:
        None
    """
    as_path = None
    if PATH_SEPARATOR in needle:
        as_path = join_path(part.strip() for part in needle.split(PATH_SEPARATOR))
    hits = []
    for record, outer in places:
        around = index.regions.ref(outer) if as_path else None
        path = join_path((around.path, record.name)) if around else record.name
        asked = (("name", record.name, needle), ("code", record.code or "", needle),
                 ("path", path, as_path))  # fmt: skip
        field = next((f for f, text, want in asked if want and want in text.casefold()), None)
        if field:
            region = index.regions.ref(outer)
            detail = region.path if region else ""
            hits.append(SearchHit(kind, str(record.id), record.name, detail, field,
                                  retired=record.retired))  # fmt: skip
    return sorted(hits, key=lambda h: (natural_key(h.label), natural_key(h.detail)))
