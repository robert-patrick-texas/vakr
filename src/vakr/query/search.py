"""Global search over the inventory index (12.1, UI-017, SEC-019).

The text is case-folded and matched as a plain substring, never as a
pattern, so no input can make matching expensive (SEC-019); it is at most
256 characters (E.29). It matches:

- devices by name, poll address, or whole UUID;
- interfaces by ``ifName``, ``ifAlias``, ``ifDescr``, or whole UUID;
- regions and sites by name, code, or path (``vakr.query.search_places``);
- carriers, carrier circuit IDs and enterprise circuit IDs from interface
  annotations; tags and groups by name.

Each kind keeps at most ``per_kind`` hits in natural order, with the full
match count in ``totals``. A UUID is compared whole: a letter or two would find
records by an ID that no page shows beside the hit (E.54 #6). Interface and
circuit hits carry the interface UUID, so a client opens the interface's full
history straight from the result (UI-017). Retired records are searchable: their
history is kept (7.5), and each hit says so (E.73 #5). Search results are filtered
by permission in the API layer (12.1).

Dependencies:
    vakr.query.catalog_index, catalog_scope, catalog_views: Index, refs, views.
    vakr.query.search_places: Regions and sites.

Safety:
    Pure and bounded by the index; credential names are never searched or shown.

Example:
    >>> from datetime import UTC, datetime
    >>> from vakr.ports.metadata import InventoryStamp
    >>> from vakr.query.catalog_index import CatalogIndex, RegionTree
    >>> stamp = InventoryStamp(0, 0)
    >>> empty = CatalogIndex({}, (), {}, RegionTree(()), {}, {}, (), False, stamp)
    >>> search_index(empty, "  ", 50, datetime(2026, 1, 1, tzinfo=UTC)).hits
    ()
"""

from collections.abc import Callable, Iterable
from datetime import datetime
from uuid import UUID

from vakr.domain.catalog import Group, Tag
from vakr.domain.enums import AdminState
from vakr.domain.interfaces import Interface
from vakr.domain.plurals import counted
from vakr.logic.natural import natural_key
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_scope import interface_ref, ref_key, retired
from vakr.query.catalog_views import SearchHit, SearchKind, SearchView
from vakr.query.search_places import find_places

ORDER = (
    SearchKind.DEVICE,
    SearchKind.INTERFACE,
    SearchKind.REGION,
    SearchKind.SITE,
    SearchKind.CARRIER,
    SearchKind.CIRCUIT,
    SearchKind.TAG,
    SearchKind.GROUP,
)
"""Kinds in the order results are listed."""


def _first(needle: str, fields: Iterable[tuple[str, str]], key: UUID | None = None) -> str | None:
    """Return the name of the first field whose text contains the needle.

    Args:
        needle: Case-folded search text.
        fields: ``(field name, text)`` pairs.
        key: The record's UUID, compared whole and last, if the search finds it by that.

    Returns:
        str | None: The matching field's name, ``id`` for the UUID, or ``None``.

    Raises:
        None
    """
    found = next((name for name, text in fields if needle in text.casefold()), None)
    return found or ("id" if key is not None and needle == str(key) else None)


def _devices(index: CatalogIndex, needle: str) -> list[SearchHit]:
    """Match devices by name, poll address, or whole UUID.

    Args:
        index: The inventory.
        needle: Case-folded text.

    Returns:
        list[SearchHit]: Hits in natural name order.

    Raises:
        None
    """
    hits = []
    for d in sorted(index.devices.values(), key=lambda d: (natural_key(d.name), str(d.id))):
        field = _first(needle, (("name", d.name), ("poll_address", d.poll_address)), d.id)
        if field:
            site = index.sites.get(d.site_id) if d.site_id else None
            hits.append(
                SearchHit(
                    SearchKind.DEVICE,
                    str(d.id),
                    d.name,
                    index.site_label(site) if site else "",
                    field,
                    device_id=d.id,
                    retired=d.admin_state is AdminState.RETIRED,
                )
            )
    return hits


def _interfaces(index: CatalogIndex, needle: str) -> tuple[list[SearchHit], list[SearchHit]]:
    """Match interfaces by their texts or whole UUID, and circuits by either circuit ID.

    Args:
        index: The inventory.
        needle: Case-folded text.

    Returns:
        tuple: Interface hits and circuit hits, each in natural order.

    Raises:
        None
    """
    found, circuits = [], []
    for i in index.interfaces:
        ref, gone = interface_ref(index, i), retired(index, i)
        label = f"{ref.device} {ref.name}"
        field = _first(
            needle,
            (
                ("if_name", i.if_name),
                ("if_alias", i.if_alias),
                ("if_descr", i.if_descr),
            ),
            i.id,
        )
        if field:
            found.append(
                (
                    ref_key(ref),
                    SearchHit(
                        SearchKind.INTERFACE,
                        str(i.id),
                        label,
                        ref.alias,
                        field,
                        i.device_id,
                        i.id,
                        gone,
                    ),
                )
            )
        ids = (("carrier_circuit_id", ref.carrier_circuit_id or ""),
               ("enterprise_circuit_id", ref.enterprise_circuit_id or ""))  # fmt: skip
        if matched := _first(needle, ids):
            detail = " ".join(x for x in (ref.carrier, label) if x)
            circuits.append(
                (
                    ref_key(ref),
                    SearchHit(
                        SearchKind.CIRCUIT,
                        str(i.id),
                        dict(ids)[matched],
                        detail,
                        matched,
                        i.device_id,
                        i.id,
                        gone,
                    ),
                )
            )
    return [h for _, h in sorted(found)], [h for _, h in sorted(circuits)]


def _named[R: Tag | Group](
    kind: SearchKind,
    records: Iterable[R],
    needle: str,
    fields: Callable[[R], tuple[tuple[str, str], ...]],
) -> list[SearchHit]:
    """Match named records (tags, groups) in natural name order.

    Args:
        kind: The hit kind.
        records: Records with ``id`` and ``name``.
        needle: Case-folded text.
        fields: The searchable fields of a record.

    Returns:
        list[SearchHit]: Hits.

    Raises:
        None
    """
    hits = []
    for r in sorted(records, key=lambda r: natural_key(r.name)):
        field = _first(needle, fields(r))
        if field:
            hits.append(SearchHit(kind, str(r.id), r.name, "", field))
    return hits


def _carriers(index: CatalogIndex, needle: str) -> list[SearchHit]:
    """Match carrier names from interface annotations, once per carrier whatever its case.

    A hit counts the interfaces that the list behind it shows: those in use, or, where each one
    is retired, the retired ones, which the page's link then asks for (E.73 #5).

    Args:
        index: The inventory.
        needle: Case-folded text.

    Returns:
        list[SearchHit]: One hit per matching carrier, with its count of interfaces.

    Raises:
        None
    """
    found: dict[str, tuple[str, list[Interface]]] = {}
    for i in index.interfaces:
        name = i.annotation.carrier or ""
        if name and needle in name.casefold():
            found.setdefault(name.casefold(), (name, []))[1].append(i)
    hits = []
    for name, all_of_it in sorted(found.values(), key=lambda kv: natural_key(kv[0])):
        live = sum(not retired(index, i) for i in all_of_it)
        shown = counted(live or len(all_of_it), "interface" if live else "retired interface")
        hits.append(SearchHit(SearchKind.CARRIER, None, name, shown, "carrier", retired=not live))
    return hits


def search_index(index: CatalogIndex, text: str, per_kind: int, now: datetime) -> SearchView:
    """Search every kind and keep ``per_kind`` hits of each.

    Args:
        index: The inventory.
        text: Search text, at most 256 characters (checked by the caller).
        per_kind: Most hits per kind.
        now: When the view is computed (UTC).

    Returns:
        SearchView: Hits in kind order, totals, and truncation.

    Raises:
        None
    """
    needle = text.strip().casefold()
    if not needle:
        return SearchView("", (), (), index.truncated, now, index.truncated)
    interfaces, circuits = _interfaces(index, needle)
    regions, sites = find_places(index, needle)
    by_kind = {
        SearchKind.DEVICE: _devices(index, needle),
        SearchKind.INTERFACE: interfaces,
        SearchKind.REGION: regions,
        SearchKind.SITE: sites,
        SearchKind.CARRIER: _carriers(index, needle),
        SearchKind.CIRCUIT: circuits,
        SearchKind.TAG: _named(
            SearchKind.TAG, index.tags.values(), needle, lambda t: (("name", t.name),)
        ),
        SearchKind.GROUP: _named(
            SearchKind.GROUP, index.groups.values(), needle, lambda g: (("name", g.name),)
        ),
    }
    hits = tuple(h for kind in ORDER for h in by_kind[kind][:per_kind])
    totals = tuple((kind.value, len(by_kind[kind])) for kind in ORDER)
    cut = index.truncated or any(len(by_kind[k]) > per_kind for k in ORDER)
    return SearchView(needle, hits, totals, cut, now, index.truncated)
