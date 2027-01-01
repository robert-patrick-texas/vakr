"""``RankingQueries``: top utilization and top errors over a window (12.2, DASH-003..005, UI-008).

Both rankings come from one ``RankingQuery.window_summaries`` scan of one
collector (MPOS-008: counters are never summed across collectors). The
interfaces of a device that it does not read come from a second, small scan
of the collector that does (E.87 #3). They keep the E.17 #13 rules:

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
from vakr.query.history_context import telemetry_trouble
from vakr.query.history_fetch import history_of
from vakr.query.history_limits import (
    RANKING_ALIGN,
    RANKING_CACHE_ENTRIES,
    RANKING_ROWS_KEPT,
    RANKING_SPANS,
    align_down,
)
from vakr.query.kept import Kept
from vakr.query.ranking_reads import with_drops, with_others
from vakr.query.ranking_rows import error_rows, utilization_rows
from vakr.query.ranking_views import (
    ErrorRow,
    RankingRequest,
    RankingView,
    UtilizationRow,
    empty_view,
)
from vakr.query.read_by import ReadBy, read_by
from vakr.query.settings import QuerySettings


@dataclass(frozen=True, slots=True)
class _Context:
    """Everything one ranking needs before its rows are built.

    Attributes:
        index: The inventory.
        by: The ranked collector, and the devices that another one reads (E.87).
        window: The aligned window.
        scan: The scan, when it could be read.
        computed_at: When the scan ran.
        base: The view to fill in.
    """

    index: CatalogIndex
    by: ReadBy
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
        self._mixed = Kept[tuple, RankingScan](RANKING_CACHE_ENTRIES)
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
        if ctx.scan is None:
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
        if ctx.scan is None:
            return ctx.base
        view = self._ranked(error_rows, ctx, request)
        rows, notes = with_drops(self._drops, self._telemetry, ctx.by, ctx.window, view.rows)
        return replace(view, rows=rows, notes=notes)

    def _ranked(
        self, rank: Callable[..., tuple], ctx: _Context, request: RankingRequest
    ) -> RankingView:
        """Rank a scan, or return what the same scan and inventory gave before (E.65).

        Args:
            rank: ``utilization_rows`` or ``error_rows``.
            ctx: The context, with a scan.
            request: The scope and the limit.

        Returns:
            RankingView: The context's view, filled in.

        Raises:
            None
        """
        usual = ctx.by.usual
        # A person who asked for this collector gets its rows alone (``others`` is empty then).
        key = (rank, usual and (usual.id, usual.position), bool(ctx.by.others), ctx.window.start,
               ctx.window.end, ctx.computed_at, ctx.index.stamp, request.scope,
               request.limit)  # fmt: skip
        rows, (named, total), of = self._rows.get(key, lambda: rank(
            ctx.index, ctx.scan, request, ctx.window, self._settings, ctx.by,
            self.candidates(ctx.index, request.scope)))  # fmt: skip
        return replace(ctx.base, rows=rows, excluded=named, excluded_total=total, candidates=of)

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
        by = read_by(index, request.collector_id, self._settings.local_collector)
        base = empty_view(kind, request, window, by.usual, index.truncated, now, self._settings)
        if by.usual is None:
            reason = "no collector has been registered yet"
            return _Context(
                index, by, window, None, None, replace(base, available=False, reason=reason)
            )
        try:
            scan, at = self._scan(by.usual.id, window)
            if by.others:
                key = (by.usual.id, window.start, window.end, index.stamp)
                scan = self._mixed.get(key, lambda: with_others(
                    self._telemetry, index, by, window, scan))  # fmt: skip
        except StorageError as exc:
            reason = telemetry_trouble(exc)
            return _Context(
                index, by, window, None, None, replace(base, available=False, reason=reason)
            )
        done = replace(base, computed_at=at, truncated=base.truncated or scan.truncated)
        return _Context(index, by, window, scan, at, done)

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
