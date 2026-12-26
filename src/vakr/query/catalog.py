"""``CatalogQueries``: the global interface list, high-priority and WAN views, search (12.1, 12.5).

Lists across devices are built from the bounded inventory index and, for
current values, one position's latest samples (``CurrentStateQuery``); the
position is the requested collector, else the local one, else the first
(one position per view, MPOS-008). Order is total and stable (API-005):

- ``priority`` (default): rank of the tier, sticky, WAN, display rank (E.42
  #4), then natural device name, then interface name, then UUID, so High
  priority interfaces come first (UI-017, DASH-001);
- ``attention``: the watched ports that are down first, then ``priority`` (E.59 #7);
- ``name``: natural device name, then interface name, then UUID;
- ``traffic`` / ``utilization``: the higher direction, largest first, with
  interfaces without a value last (missing is never zero); ``_in`` and
  ``_out`` compare one direction (E.59 #9).

Paging is by offset over the ordered list with ``total`` and
``next_offset``; pages are 1 to 500 rows (E.19). Current values are read
only for the devices on the page unless the order needs them all.
``pinned`` answers chosen interfaces in a dashboard's order (UI-004).

Dependencies:
    vakr.ports.telemetry: Current interface state.
    vakr.query.*: Index, scope, rows, search, and views.

Safety:
    Read-only and bounded (E.19, E.29); telemetry trouble leaves the rows
    in place with "—" and the reason, never zeros.

Example:
    >>> from vakr.adapters.memory import memory_uow_factory
    >>> CatalogQueries(memory_uow_factory(), None).interface_list().total
    0
"""

from collections.abc import Callable, Sequence
from copy import copy
from dataclasses import replace

from vakr.domain.checks import require_int
from vakr.domain.enums import InterestClass
from vakr.domain.ids import CollectorId, InterfaceId
from vakr.domain.interfaces import Interface
from vakr.domain.paging import MAX_PAGE_LIMIT
from vakr.ports.clock import Clock, SystemClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.ports.telemetry import TelemetryBackend
from vakr.query.catalog_index import CatalogIndex, IndexCache
from vakr.query.catalog_order import (
    OK,
    InterfaceListRequest,
    check_text,
    matches_text,
)
from vakr.query.catalog_scope import InterfaceScope, interface_ref, retired
from vakr.query.catalog_views import InterfaceListView, SearchView
from vakr.query.dashboard_views import GONE, RETIRED, PinnedEntry, PinnedRows
from vakr.query.history_context import pick_collector
from vakr.query.history_limits import OVERVIEW_ROWS, SEARCH_HITS_PER_KIND
from vakr.query.interface_sorts import Cut, InterfaceSort, ordered
from vakr.query.list_reader import list_rows
from vakr.query.port_samples import SeenPorts
from vakr.query.search import search_index
from vakr.query.settings import QuerySettings


class CatalogQueries:
    """Cross-device interface views and global search."""

    def __init__(
        self,
        metadata: MetadataUnitOfWorkFactory,
        telemetry: Callable[[], TelemetryBackend] | None,
        settings: QuerySettings | None = None,
        clock: Clock | None = None,
        index: IndexCache | None = None,
    ) -> None:
        """Bind the service.

        Args:
            metadata: Opens a metadata unit of work.
            telemetry: Opens a telemetry view; ``None`` when no store exists yet.
            settings: Defaults and bounds.
            clock: Time source.
            index: Shared inventory index; a private one when ``None``.

        Returns:
            None

        Raises:
            None
        """
        self._telemetry = telemetry
        self._settings = settings or QuerySettings()
        self._clock = clock or SystemClock()
        self._index = index or IndexCache(metadata, self._settings)
        self._seen: SeenPorts | None = None
        self._held: CatalogIndex | None = None

    def for_one_answer(self) -> CatalogQueries:
        """Return the same service for one answer of many lists (E.61 #13).

        Its lists read the inventory and each port once, so the sections of one page never show
        two readings of one port, and ten sections cost little more than one. Use it for one
        answer only: it never reads them again.

        Args:
            None

        Returns:
            CatalogQueries: The service, with a memory of its own.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        one = copy(self)
        one._seen, one._held = SeenPorts(), self._index.get()
        return one

    def interface_list(
        self, request: InterfaceListRequest | None = None,
        chosen: Sequence[Interface] | None = None,
    ) -> InterfaceListView:  # fmt: skip
        """Return one page of the interface list across every device (12.5).

        Args:
            request: Search, scope, sort, page, and position; defaults when ``None``.
            chosen: The interfaces in scope, when one answer has picked them (``PagePorts``): in
                order when ``sort`` is ``priority``. The request's search and scope then do nothing.

        Returns:
            InterfaceListView: Rows, totals, and the position shown.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        request = request or InterfaceListRequest()
        now, index = self._clock.now_utc(), self.inventory()
        cut = Cut(request.sort, request.offset, request.limit, request.state)
        if chosen is None:
            needle = request.search.strip().casefold()
            shown = chosen = [i for i in request.scope.select(index)
                              if matches_text(index, i, needle)]  # fmt: skip
        elif cut.sort is InterfaceSort.PRIORITY and cut.state is None:  # in order: take the page
            shown = chosen[cut.offset : cut.offset + cut.limit]
            cut = cut._replace(offset=0)
        else:
            shown = chosen
        collector = pick_collector(
            index.collectors, request.collector_id, self._settings.local_collector
        )
        listed = ordered(
            index, shown, cut,
            list_rows(self._telemetry, collector, now, self._settings, self._seen),
        )  # fmt: skip
        total = listed.total + len(chosen) - len(shown)
        end = request.offset + len(listed.rows)
        return InterfaceListView(
            rows=listed.rows,
            total=total,
            offset=request.offset,
            limit=request.limit,
            next_offset=end if end < total else None,
            truncated=index.truncated,
            collector_id=collector.id if collector else None,
            position=collector.position if collector else "",
            telemetry=listed.telemetry,
            generated_at=now,
            unknown=listed.unknown,
        )

    def high_priority(
        self, limit: int = OVERVIEW_ROWS, collector_id: CollectorId | None = None
    ) -> InterfaceListView:
        """Return the High priority interfaces, in list order (DASH-001, UI-008, META-011).

        Args:
            limit: Rows, 1 to 500.
            collector_id: Position whose current values to show.

        Returns:
            InterfaceListView: The first page of them.

        Raises:
            ValidationError: If ``limit`` is out of range.
            StorageError: If the metadata store cannot be read.
        """
        scope = InterfaceScope(interest=InterestClass.HIGH)
        return self.interface_list(
            InterfaceListRequest(scope=scope, limit=limit, collector_id=collector_id)
        )

    def wan_circuits(
        self,
        scope: InterfaceScope | None = None,
        limit: int = MAX_PAGE_LIMIT,
        collector_id: CollectorId | None = None,
    ) -> InterfaceListView:
        """Return WAN circuits with carrier, circuit, capacity, and state (DASH-002).

        Group them by ``ref.carrier`` or ``ref.site`` for the carrier and
        site views (UI-008); rows are in name order so groups stay stable.

        Args:
            scope: Further filters (site, region, carrier, ...); WAN only is always applied.
            limit: Rows, 1 to 500.
            collector_id: Position whose current values to show.

        Returns:
            InterfaceListView: WAN circuits.

        Raises:
            ValidationError: If ``limit`` is out of range.
            StorageError: If the metadata store cannot be read.
        """
        wan = replace(scope or InterfaceScope(), wan_only=True)
        return self.interface_list(
            InterfaceListRequest(
                scope=wan, sort=InterfaceSort.NAME, limit=limit, collector_id=collector_id
            )
        )

    def inventory(self) -> CatalogIndex:
        """Return the shared bounded inventory index (for names and filters).

        Args:
            None

        Returns:
            CatalogIndex: The index, reread only after a metadata change; for one answer, the
            one that it began with.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        return self._held or self._index.get()

    def pinned(
        self, ids: Sequence[InterfaceId], collector_id: CollectorId | None = None
    ) -> PinnedRows:
        """Return chosen interfaces in the order given, with current values (UI-004).

        A retired interface (or one on a retired device) keeps its place with
        its names and the note ``retired``; one the index does not hold keeps
        it with ``no longer exists``. Neither has values.

        Args:
            ids: Interface UUIDs, in display order (at most a widget's 50).
            collector_id: Position whose current values to show.

        Returns:
            PinnedRows: One entry per UUID, the telemetry state, and the position.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        index = self.inventory()
        by_id = {i.id: i for i in index.interfaces}
        collector = pick_collector(index.collectors, collector_id, self._settings.local_collector)
        live = [by_id[i] for i in ids if i in by_id and not retired(index, by_id[i])]
        now = self._clock.now_utc()
        reader = list_rows(self._telemetry, collector, now, self._settings, self._seen)
        found, telemetry = {}, OK
        if live:
            ports, telemetry = reader(index, live)
            found = {i.id: ports.row(i) for i in live}
        entries = tuple(
            PinnedEntry(i, found[i], None, None) if i in found
            else PinnedEntry(i, None, interface_ref(index, by_id[i]), RETIRED) if i in by_id
            else PinnedEntry(i, None, None, GONE)
            for i in ids
        )  # fmt: skip
        return PinnedRows(entries, telemetry, collector.id if collector else None,
                          collector.position if collector else "")  # fmt: skip

    def search(self, text: str, per_kind: int = SEARCH_HITS_PER_KIND) -> SearchView:
        """Search devices, interfaces, regions, sites, circuits, and labels (12.1).

        Args:
            text: Search text, at most 256 characters; plain substring, no patterns.
            per_kind: Most hits per kind, 1 to 500.

        Returns:
            SearchView: Hits in kind order with totals.

        Raises:
            ValidationError: If the text is too long or ``per_kind`` out of range.
            StorageError: If the metadata store cannot be read.
        """
        check_text(text)
        require_int(per_kind, "per_kind", minimum=1, maximum=MAX_PAGE_LIMIT)
        return search_index(self._index.get(), text, per_kind, self._clock.now_utc())
