"""Downsampled series on the fixed width ladder (blueprint 10.6, ADR-021, E.19).

The port's series return one point per observation and truncate at the
cap, which suits 1-24 hour graphs. A 7-day or 30-day graph needs server
side downsampling instead, so ``downsampled_series`` picks the narrowest
ladder width (60 s ... 1 day) that keeps the whole window within the point
cap and returns one point per UTC-aligned bucket: the mean, with the min
and max envelope so peaks survive, and the union of quality flags. A
bucket with no samples is an explicit ``None`` gap (STORE-012).

Native buckets are aggregated in SQL (``GROUP BY`` bucket and quality
flags over the same ``UNION ALL`` of key ranges as raw series; SQLite has
no bitwise-OR aggregate, so the few flag combinations per bucket are
merged in Python). Before the native horizon, 15-minute rollups are
re-bucketed to at least 15 minutes: the valid-weighted mean, the minimum
of minimums, and the maximum of maximums. Each span's resolution and
bucket width are disclosed (STATE-005). A caller may force one source for
the whole window (``source``); the bucketing rules are the backend-neutral
ones in ``vakr.domain.downsampling``, which the memory adapter shares
(``HistoryQuery.downsampled_series``, M4).

The averages of the quarter-hours (``quarters``, E.72) come from the same read of the
rollups and in the same snapshot. Only the part of a window that the graph reads from
native samples has its rollups read beside them.

Dependencies:
    vakr.adapters.sqlite.telemetry.*: Read helpers and rollup reads.
    vakr.domain: Series read models, spans, and the bucketing rules.

Safety:
    Every result has at most ``max_points`` points; table names come from
    the catalog.

Example:
    >>> ladder_width(86_400, 1200), ladder_width(30 * 86_400, 1200)
    (120, 3600)
"""

# Aggregation SQL interpolates checked partition names and integer widths only.
# ruff: noqa: S608

import sqlite3
from collections import defaultdict
from dataclasses import replace
from uuid import UUID

from vakr.adapters.sqlite.telemetry.keys import find_key
from vakr.adapters.sqlite.telemetry.layout import FAMILY_OF
from vakr.adapters.sqlite.telemetry.reads import (
    horizon,
    metric_union,
    native_start,
    sources,
    subject_key,
)
from vakr.adapters.sqlite.telemetry.rollup_reads import stored_slots
from vakr.adapters.sqlite.telemetry.store import SqliteTelemetryStore
from vakr.domain.downsampling import (
    Cell,
    downsample_spans,
    downsampled,
    ladder_width,
    slot_times,
)
from vakr.domain.enums import SeriesSource
from vakr.domain.errors import ValidationError
from vakr.domain.ids import CollectorId
from vakr.domain.quarters import QUARTER_US, quarter_averages
from vakr.domain.rollups import ROLLUP_BUCKET_SECONDS
from vakr.domain.series import (
    MAX_SERIES_POINTS,
    Metric,
    Series,
    SeriesResolution,
    TimeWindow,
)
from vakr.domain.timestamps import from_epoch_us, to_epoch_us

__all__ = ["downsampled_series", "ladder_width"]

_US = 1_000_000


def downsampled_series(
    store: SqliteTelemetryStore, subject: UUID, collector: CollectorId, metric: Metric,
    window: TimeWindow, max_points: int, source: SeriesSource | None = None, *,
    quarters: bool = False,
) -> Series:  # fmt: skip
    """Return a bucketed series as the module docstring describes.

    Args:
        store: The open store.
        subject: Interface or device.
        collector: The collector.
        metric: The metric.
        window: The window.
        max_points: Point cap, 1 to ``MAX_SERIES_POINTS``.
        source: ``None`` to split at the native horizon, else the one source
            for the whole window.
        quarters: Also give the averages of the quarter-hours (E.72).

    Returns:
        Series: Points per bucket, spans with their widths, and truncation.

    Raises:
        ValidationError: If ``max_points`` is out of range.
    """
    if not 1 <= max_points <= MAX_SERIES_POINTS:
        raise ValidationError("max_points is out of range", field="max_points")
    rolled: dict[int, float | None] = {}
    with store.reading() as conn:
        cut_us = horizon(conn)
        cut = None if cut_us is None else from_epoch_us(cut_us)
        spans = downsample_spans(window, cut, rollups=True, source=source)

        def native(bounds: tuple[int, int], width: int = ROLLUP_BUCKET_SECONDS) -> dict[int, Cell]:
            """Fold native samples, into quarter-hours unless told otherwise.

            Args:
                bounds: ``(start_us, end_us)`` to read.
                width: Bucket width in seconds.

            Returns:
                dict[int, Cell]: Bucket index to its merged aggregates.

            Raises:
                sqlite3.Error: If the query fails.
            """
            return _native_cells(store, conn, subject, collector, metric, bounds, width)

        def read(span: SeriesResolution, bounds: tuple[int, int], width: int) -> dict[int, Cell]:
            """Fold one span from its own source.

            Args:
                span: The span.
                bounds: ``(start_us, end_us)`` of it.
                width: Its bucket width in seconds.

            Returns:
                dict[int, Cell]: Bucket index to its merged aggregates.

            Raises:
                StorageError: If a stored payload is damaged.
            """
            if span.source is SeriesSource.NATIVE:
                return native(bounds, width)
            return _rollup_cells(store, conn, subject, collector, metric, bounds, width, rolled)

        series = downsampled(subject, collector, metric, window, max_points, spans, read)
        if not quarters:
            return series
        for span in (s for s in spans if s.source is SeriesSource.NATIVE):
            _rollup_cells(store, conn, subject, collector, metric,
                          (to_epoch_us(span.start), to_epoch_us(span.end)), ROLLUP_BUCKET_SECONDS,
                          rolled)  # fmt: skip
        return replace(series, quarters=quarter_averages(window, cut, rolled, native))


def _native_cells(
    store: SqliteTelemetryStore, conn: sqlite3.Connection, subject: UUID, collector: UUID,
    metric: Metric, bounds: tuple[int, int], width: int,
) -> dict[int, Cell]:  # fmt: skip
    """Aggregate native samples per bucket in SQL.

    Args:
        store: The store.
        conn: Connection inside the read transaction.
        subject: Interface or device.
        collector: The collector.
        metric: The metric.
        bounds: ``(start_us, end_us)`` of the native span.
        width: Bucket width in seconds.

    Returns:
        dict[int, Cell]: Bucket index to its merged aggregates.

    Raises:
        sqlite3.Error: If the query fails.
    """
    family = FAMILY_OF[metric.observation_type]
    s = subject_key(conn, store.keys, family, subject)
    c = find_key(conn, store.keys, "collector", collector)
    cells: dict[int, Cell] = defaultdict(Cell)
    if s is None or c is None:
        return cells
    # A forced native span may start before the horizon; expired rows must not count.
    start = native_start(conn, bounds[0])
    where = "series_key = :s AND collector_key = :c AND ts_us >= :a AND ts_us < :b"
    arms = metric_union(conn, metric, "ts_us, quality_flags",
                        sources(conn, family, start, bounds[1]), where)  # fmt: skip
    rows = conn.execute(
        f"SELECT ts_us / {int(width) * _US}, quality_flags, count(*), count(v), min(v), max(v), "
        "total(v), min(ts_us), max(ts_us), max(CASE WHEN v IS NOT NULL THEN ts_us END) "
        f"FROM ({arms}) GROUP BY 1, 2",
        {"s": s, "c": c, "a": start, "b": bounds[1]},
    )
    for bucket, flags, count, valid, low, high, total, *times in rows:
        lo, hi = (None, None) if low is None else (float(low), float(high))
        cells[bucket].add(count, valid, lo, hi, float(total), flags, tuple(times))
    return cells


def _rollup_cells(
    store: SqliteTelemetryStore, conn: sqlite3.Connection, subject: UUID, collector: UUID,
    metric: Metric, bounds: tuple[int, int], width: int, rolled: dict[int, float | None],
) -> dict[int, Cell]:  # fmt: skip
    """Re-bucket stored 15-minute rollups to ``width``.

    Args:
        store: The store.
        conn: Connection inside the read transaction.
        subject: Interface or device.
        collector: The collector.
        metric: The metric.
        bounds: ``(start_us, end_us)`` of the rollup span.
        width: Bucket width in seconds, at least 15 minutes.
        rolled: Receives the mean of each rollup by its quarter-hour.

    Returns:
        dict[int, Cell]: Bucket index to its merged aggregates.

    Raises:
        StorageError: If a stored payload is damaged.
        sqlite3.Error: If a query fails.
    """
    cells: dict[int, Cell] = defaultdict(Cell)
    for start, _seconds, a in stored_slots(store, conn, subject, collector, metric, bounds,
                                           ROLLUP_BUCKET_SECONDS):  # fmt: skip
        rolled[start // QUARTER_US] = a.mean if a.valid_count else None
        cells[start // (width * _US)].add(a.sample_count, a.valid_count, a.minimum, a.maximum,
                                          (a.mean or 0.0) * a.valid_count, a.quality,
                                          slot_times(start, a.valid_count))  # fmt: skip
    return cells
