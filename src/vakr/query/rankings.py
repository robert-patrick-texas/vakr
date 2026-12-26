"""``RankingQueries``: top utilization and top errors over a window (12.2, DASH-003..005, UI-008).

Both rankings come from one ``RankingQuery.window_summaries`` scan of one
collector (MPOS-008: counters are never summed across collectors) and keep
the E.17 #13 rules:

- utilization ranks by the higher of the inbound and outbound nearest-rank
  p95 over the window, each divided by the capacity in its direction; on a tie
  the inbound direction is reported. Only interfaces with a utilization
  denominator rank (E.17 #15: tunnels and other logical interfaces are
  excluded with the reason unless a person stated a capacity);
- errors rank by valid input plus output error deltas; errors per million
  packets only when every counted sample had packet deltas; interfaces with
  zero errors still rank, at the bottom;
- samples without a valid baseline never count; every row shows its
  coverage, and interfaces without usable samples are listed as excluded.

Windows are 15 minutes (the DASH-003 default), 1 hour, 6 hours, or 24
hours, ending on an E.28 alignment step; a scan is reused for the same
collector and aligned window (``RANKING_CACHE_ENTRIES``), so dashboard
refreshes do not repeat it, and those who ask at one time share it. What a
scan ranks to is kept too, until the inventory changes (E.65). Create one
service per process and share it.

Dependencies:
    vakr.ports.metadata, vakr.ports.telemetry: Inventory and the ranking port.
    vakr.logic.ranking: Expected samples and exclusion words.
    vakr.query.*: Index, scope, capacity, and views.

Safety:
    Read-only and bounded (one day at most, E.28); telemetry trouble makes
    the ranking unavailable with the reason, never empty or zero.

Example:
    >>> from vakr.adapters.memory import memory_telemetry_factory, memory_uow_factory
    >>> view = RankingQueries(memory_uow_factory(), memory_telemetry_factory()).top_errors()
    >>> view.available, view.reason
    (False, 'no collector has been registered yet')
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from vakr.domain.catalog import Collector
from vakr.domain.errors import StorageError
from vakr.domain.ids import CollectorId, InterfaceId
from vakr.domain.interfaces import Interface
from vakr.domain.series import TimeWindow
from vakr.ports.clock import Clock, SystemClock
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.rankings import DropTotals, RankingScan
from vakr.query.catalog_index import CatalogIndex, IndexCache
from vakr.query.catalog_scope import InterfaceScope
from vakr.query.history_context import pick_collector
from vakr.query.history_fetch import history_of
from vakr.query.history_limits import (
    RANKING_ALIGN,
    RANKING_CACHE_ENTRIES,
    RANKING_ROWS_KEPT,
    RANKING_SPANS,
    align_down,
)
from vakr.query.kept import Kept
from vakr.query.ranking_rows import beside, error_rows, utilization_rows
from vakr.query.ranking_views import (
    ErrorRow,
    RankingRequest,
    RankingView,
    UtilizationRow,
    empty_view,
)
from vakr.query.settings import QuerySettings


@dataclass(frozen=True, slots=True)
class _Context:
    """Everything one ranking needs before its rows are built.

    Attributes:
        index: The inventory.
        collector: The ranked collector, if any.
        window: The aligned window.
        scan: The scan, when it could be read.
        computed_at: When the scan ran.
        base: The view to fill in.
    """

    index: CatalogIndex
    collector: Collector | None
    window: TimeWindow
    scan: RankingScan | None
    computed_at: datetime | None
    base: RankingView


class RankingQueries:
    """Top-N rankings over the ports, with a small scan cache."""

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
        self._scans = Kept[tuple, tuple[RankingScan, datetime]](RANKING_CACHE_ENTRIES)
        self._rows = Kept[tuple, tuple](RANKING_ROWS_KEPT)
        self._drops = Kept[tuple, Mapping[InterfaceId, DropTotals]](RANKING_ROWS_KEPT)
        self._chosen = Kept[tuple, Sequence[Interface]](1)  # one of an old inventory holds it

    def candidates(self, index: CatalogIndex, scope: InterfaceScope) -> Sequence[Interface]:
        """List the interfaces in a scope; the last list is kept for its inventory (E.68 #2).

        Args:
            index: The inventory.
            scope: Which interfaces may rank.

        Returns:
            Sequence[Interface]: Those in scope, in index order.

        Raises:
            None
        """
        return self._chosen.get((index.stamp, scope), lambda: tuple(scope.select(index)))

    def top_utilization(self, request: RankingRequest | None = None) -> RankingView[UtilizationRow]:
        """Rank interfaces by directional p95 utilization (DASH-003, E.17 #13, #15).

        Args:
            request: Window, limit, collector, and scope; defaults when ``None``.

        Returns:
            RankingView[UtilizationRow]: Rows, exclusions, and coverage.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        request = request or RankingRequest()
        ctx = self._context(request, "utilization")
        if ctx.scan is None or ctx.collector is None:
            return ctx.base
        return self._ranked(utilization_rows, ctx, request)

    def top_errors(self, request: RankingRequest | None = None) -> RankingView[ErrorRow]:
        """Rank interfaces by valid error deltas (DASH-004, E.17 #13).

        Args:
            request: Window, limit, collector, and scope; defaults when ``None``.

        Returns:
            RankingView[ErrorRow]: Rows, exclusions, and coverage.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        request = request or RankingRequest()
        ctx = self._context(request, "errors")
        if ctx.scan is None or ctx.collector is None:
            return ctx.base
        view = self._ranked(error_rows, ctx, request)
        rows, notes = self._with_drops(ctx.collector.id, ctx.window, view.rows)
        return replace(view, rows=rows, notes=notes)

    def _ranked(
        self, rank: Callable[..., tuple], ctx: _Context, request: RankingRequest
    ) -> RankingView:
        """Rank a scan, or return what the same scan and inventory gave before (E.65).

        Args:
            rank: ``utilization_rows`` or ``error_rows``.
            ctx: The context, with a scan and its collector.
            request: The scope and the limit.

        Returns:
            RankingView: The context's view, filled in.

        Raises:
            None
        """
        position = ctx.collector.position if ctx.collector else ""
        key = (rank, ctx.collector and ctx.collector.id, position, ctx.window.start,
               ctx.window.end, ctx.computed_at, ctx.index.stamp, request.scope,
               request.limit)  # fmt: skip
        rows, (named, total), of = self._rows.get(key, lambda: rank(
            ctx.index, ctx.scan, request, ctx.window, self._settings, position,
            self.candidates(ctx.index, request.scope)))  # fmt: skip
        return replace(ctx.base, rows=rows, excluded=named, excluded_total=total, candidates=of)

    def _with_drops(
        self, collector: CollectorId, window: TimeWindow, rows: tuple[ErrorRow, ...]
    ) -> tuple[tuple[ErrorRow, ...], tuple[str, ...]]:
        """Put the packets dropped in the window beside the ranked errors (E.57 #15).

        Args:
            collector: The ranked collector.
            window: The aligned window.
            rows: The rows, in rank order; the order stays.

        Returns:
            tuple: The rows with their drops, and a note when drops could not be read.

        Raises:
            None
        """
        backend = self._telemetry
        if not rows or backend is None:
            return rows, ()
        ids = [r.interface.interface_id for r in rows]
        try:
            found = self._drops.get(  # a read that fails is not kept
                (collector, window.start, window.end, tuple(ids)),
                lambda: history_of(backend()).discard_totals(collector, window, ids),
            )
        except StorageError as exc:
            return rows, (f"Dropped packets are unavailable: {exc}",)
        return tuple(
            beside(r, found.get(i, DropTotals())) for r, i in zip(rows, ids, strict=True)
        ), ()

    def _context(self, request: RankingRequest, kind: str) -> _Context:
        """Read the inventory, choose the collector, align the window, and scan.

        Args:
            request: The request.
            kind: ``utilization`` or ``errors``.

        Returns:
            _Context: The context; ``scan`` is ``None`` when unavailable.

        Raises:
            StorageError: If the metadata store cannot be read.
        """
        now = self._clock.now_utc()
        index = self._index.get()
        end = datetime.fromtimestamp(
            align_down(now.timestamp(), RANKING_ALIGN[request.window]), UTC
        )
        window = TimeWindow(end - RANKING_SPANS[request.window], end)
        collector = pick_collector(
            index.collectors, request.collector_id, self._settings.local_collector
        )
        base = empty_view(kind, request, window, collector, index.truncated, now, self._settings)
        if collector is None:
            reason = "no collector has been registered yet"
            return _Context(
                index, None, window, None, None, replace(base, available=False, reason=reason)
            )
        try:
            scan, at = self._scan(collector.id, window)
        except StorageError as exc:
            reason = f"telemetry unavailable: {exc}"
            return _Context(
                index, collector, window, None, None, replace(base, available=False, reason=reason)
            )
        done = replace(base, computed_at=at, truncated=base.truncated or scan.truncated)
        return _Context(index, collector, window, scan, at, done)

    def _scan(self, collector: CollectorId, window: TimeWindow) -> tuple[RankingScan, datetime]:
        """Return the scan for one collector and aligned window, reusing a cached one.

        Args:
            collector: The collector.
            window: The aligned window.

        Returns:
            tuple: The scan and when it ran.

        Raises:
            StorageError: If there is no telemetry store or it cannot be read.
        """
        backend = self._telemetry
        if backend is None:
            raise StorageError("no telemetry database yet", retryable=False)
        return self._scans.get(
            (collector, window.start, window.end),
            lambda: (history_of(backend()).window_summaries(collector, window),
                     self._clock.now_utc()),
        )  # fmt: skip
