"""In-memory ``HistoryQuery``: the reference downsampling and ranking summaries (M4).

Selection is a scan over the store; bucketing follows
``vakr.domain.downsampling`` and percentiles use ``vakr.logic.stats.p95``,
so this is the behaviour every other backend's ``HistoryQuery`` must match
(``tests/contract/contract_telemetry_history.py``).

Dependencies:
    vakr.adapters.memory.telemetry_store: Storage.
    vakr.domain, vakr.logic.stats: Bucketing rules and the shared p95.
    vakr.ports.telemetry.rankings: Result types and bounds.

Safety:
    Every read is bounded by a window and a point cap or row limit.

Example:
    >>> from vakr.adapters.memory.telemetry_store import MemoryTelemetryStore
    >>> MemoryHistoryQuery(MemoryTelemetryStore()).__class__.__name__
    'MemoryHistoryQuery'
"""

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import replace
from uuid import UUID

from vakr.adapters.memory.telemetry_cells import native_cells, rollup_cells
from vakr.adapters.memory.telemetry_store import MemoryTelemetryStore
from vakr.domain.checks import require_int
from vakr.domain.downsampling import Cell, downsample_spans, downsampled
from vakr.domain.enums import SeriesSource
from vakr.domain.ids import CollectorId, InterfaceId
from vakr.domain.observations import InterfaceObservation
from vakr.domain.quality import Quality
from vakr.domain.quarters import quarter_averages
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS
from vakr.domain.series import (
    MAX_SERIES_POINTS,
    Metric,
    Series,
    SeriesResolution,
    TimeWindow,
)
from vakr.domain.timestamps import to_epoch_us
from vakr.logic.stats import p95
from vakr.ports.telemetry.rankings import (
    MAX_RANKED_INTERFACES,
    DropTotals,
    RankingScan,
    WindowSummary,
    check_discard_bounds,
    check_ranking_bounds,
)

_US = 1_000_000


class MemoryHistoryQuery:
    """``HistoryQuery`` over a ``MemoryTelemetryStore``."""

    def __init__(self, store: MemoryTelemetryStore) -> None:
        """Bind the query.

        Args:
            store: The store.

        Returns:
            None

        Raises:
            None
        """
        self._store = store

    def downsampled_series(
        self, subject_id: UUID, collector_id: CollectorId, metric: Metric, window: TimeWindow,
        *, max_points: int = MAX_SERIES_POINTS, source: SeriesSource | None = None,
        quarters: bool = False,
    ) -> Series:  # fmt: skip
        """Return a series bucketed on the fixed width ladder; see the port.

        Args:
            subject_id: Interface or device.
            collector_id: The collector.
            metric: The metric.
            window: The window.
            max_points: Point cap, 1 to ``MAX_SERIES_POINTS``.
            source: ``None`` to split at the native horizon, else one source throughout.
            quarters: Also give the averages of the quarter-hours (E.72).

        Returns:
            Series: One point per bucket, gaps as ``None``.

        Raises:
            ValidationError: If ``max_points`` is out of range or rollups are
                forced on a store without them.
        """
        require_int(max_points, "max_points", minimum=1, maximum=MAX_SERIES_POINTS)
        store, which = self._store, (subject_id, collector_id, metric)
        rolled: dict[int, float | None] = {}
        spans = downsample_spans(window, store.horizon, rollups=store.capabilities.rollups,
                                 source=source)  # fmt: skip

        def read(span: SeriesResolution, bounds: tuple[int, int], width: int) -> dict[int, Cell]:
            """Fold one span from its own source.

            Args:
                span: The span.
                bounds: ``(start_us, end_us)`` of it.
                width: Its bucket width in seconds.

            Returns:
                dict[int, Cell]: Bucket index to its folded aggregates.

            Raises:
                None
            """
            if span.source is SeriesSource.ROLLUP:
                return rollup_cells(store, which, bounds, width, rolled)
            return native_cells(store, which, bounds, width)

        series = downsampled(subject_id, collector_id, metric, window, max_points, spans, read)
        if not quarters:
            return series
        whole = (to_epoch_us(window.start), to_epoch_us(window.end))
        if store.capabilities.rollups:
            rollup_cells(store, which, whole, ROLLUP_BUCKET_SECONDS, rolled)
        averages = quarter_averages(
            window, store.horizon, rolled,
            lambda bounds: native_cells(store, which, bounds, ROLLUP_BUCKET_SECONDS),
        )  # fmt: skip
        return replace(series, quarters=averages)

    def window_summaries(
        self, collector_id: CollectorId, window: TimeWindow, *, limit: int = MAX_RANKED_INTERFACES
    ) -> RankingScan:
        """Return every interface's p95 rates and error totals; see the port.

        Args:
            collector_id: The collector.
            window: The window.
            limit: Most rows.

        Returns:
            RankingScan: Rows ordered by interface UUID text.

        Raises:
            ValidationError: If the window or limit is out of bounds.
        """
        check_ranking_bounds(window.duration.total_seconds(), limit)
        found: dict[InterfaceId, list[InterfaceObservation]] = defaultdict(list)
        for o in list(self._store.observations.values()):
            mine = isinstance(o, InterfaceObservation) and o.collector_id == collector_id
            if mine and window.contains(o.timestamp):
                found[o.interface_id].append(o)
        rows = [_summary(iface, found[iface]) for iface in sorted(found, key=str)[:limit]]
        return RankingScan(tuple(rows), len(found) > limit)

    def discard_totals(
        self, collector_id: CollectorId, window: TimeWindow, interfaces: Sequence[InterfaceId]
    ) -> Mapping[InterfaceId, DropTotals]:
        """Return the packets a few interfaces dropped over the window; see the port.

        Args:
            collector_id: The collector.
            window: The window, at most one day.
            interfaces: At most 100 interfaces.

        Returns:
            Mapping: The totals, each direction by itself.

        Raises:
            ValidationError: If the window or the number of interfaces is out of bounds.
        """
        check_discard_bounds(window.duration.total_seconds(), len(interfaces))
        wanted: set[InterfaceId] = set(interfaces)
        found: dict[InterfaceId, list[InterfaceObservation]] = defaultdict(list)
        for o in list(self._store.observations.values()):
            mine = isinstance(o, InterfaceObservation) and o.collector_id == collector_id
            if mine and o.interface_id in wanted and window.contains(o.timestamp):
                found[o.interface_id].append(o)
        return {iface: _drops(samples) for iface, samples in found.items()}


def _drops(samples: list[InterfaceObservation]) -> DropTotals:
    """Total one interface's drops by the port's rules (E.57 #15).

    Args:
        samples: Its samples in the window.

    Returns:
        DropTotals: Each direction's sum, or ``None`` without a difference, and what the
        device does not count.

    Raises:
        None
    """
    ins = [o.in_discard_delta for o in samples if o.in_discard_delta is not None]
    outs = [o.out_discard_delta for o in samples if o.out_discard_delta is not None]
    return DropTotals(
        sum(ins) if ins else None,
        sum(outs) if outs else None,
        any(Quality.IN_DISCARDS_UNSUPPORTED in o.quality for o in samples),
        any(Quality.OUT_DISCARDS_UNSUPPORTED in o.quality for o in samples),
    )


def _summary(iface: InterfaceId, samples: list[InterfaceObservation]) -> WindowSummary:
    """Summarise one interface's samples by the port's rules.

    Args:
        iface: The interface.
        samples: Its samples in the window.

    Returns:
        WindowSummary: Counts, p95 rates, and error totals.

    Raises:
        None
    """
    ins = [o.in_bps for o in samples if o.in_bps is not None]
    outs = [o.out_bps for o in samples if o.out_bps is not None]
    both = (o for o in samples if o.in_error_delta is not None)
    counted = [o for o in both if o.out_error_delta is not None]
    return WindowSummary(
        iface, len(samples), len(ins), len(outs),
        p95(ins) if ins else None, p95(outs) if outs else None, len(counted),
        sum(o.in_error_delta or 0 for o in counted), sum(o.out_error_delta or 0 for o in counted),
        _packets(counted),
    )  # fmt: skip


def _packets(counted: list[InterfaceObservation]) -> int | None:
    """Sum the packet deltas of counted samples, when every one has them (E.17 #13).

    Args:
        counted: Samples with both error deltas.

    Returns:
        int | None: ``round(fsum((in_pps + out_pps) x elapsed))``; ``None`` when
        a sample lacks a packet rate or its elapsed time, or none counted.

    Raises:
        None
    """
    products: list[float] = []
    for o in counted:
        if o.in_pps is None or o.out_pps is None or o.sample_elapsed_us is None:
            return None
        products.append((o.in_pps + o.out_pps) * o.sample_elapsed_us)
    # fsum: the correctly rounded sum, whatever order or split the samples come in.
    return round(math.fsum(products) / _US) if counted else None
