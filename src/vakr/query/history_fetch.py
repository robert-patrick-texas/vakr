"""Read one graph series through the telemetry ports and dress it for display (10.6, E.19).

``read_series`` follows a ``Plan``: a raw read (``ObservationQuery``, one
point per observation, E.19 gap points inserted inside native spans) or a
bucketed read (``HistoryQuery.downsampled_series``, every bucket present but
an edge in which no poll was due yet, min/max envelope). Either way the
result is one collector's evidence for one metric (MPOS-008), with its
resolution spans, truncation, gap count, markers, and when its newest value
was measured. ``scale`` turns bits per second into percent of capacity for
utilization graphs; ``None`` stays ``None``.

Dependencies:
    vakr.ports.telemetry, history: The read ports.
    vakr.query.history_markers, history_requests, history_views: Gaps, plans, views.

Safety:
    Every read is bounded by the window and ``max_points``. Storage trouble
    raises ``StorageError`` for the caller to report; it is never turned
    into an empty or zero series.

Example:
    >>> from vakr.adapters.memory import memory_telemetry_factory
    >>> history_of(memory_telemetry_factory()()).__class__.__name__
    'MemoryHistoryQuery'
"""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import cast
from uuid import UUID

from vakr.domain.catalog import Collector
from vakr.domain.enums import ObservationType, SeriesSource
from vakr.domain.errors import StorageError
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.domain.quality import DISCARD_FLAGS, Quality
from vakr.domain.series import Metric, Series, SeriesPoint, TimeWindow
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.history import HistoryQuery
from vakr.query.history_ends import quiet_ends, without_edges
from vakr.query.history_grid import without_false_gaps
from vakr.query.history_markers import (
    DROP_GAP_TEXT,
    GAP_TEXT,
    NO_DROP_COUNTER_TEXT,
    insert_gaps,
    markers,
    point_view,
)
from vakr.query.history_parts import partial_steps
from vakr.query.history_percentile import PercentileAsk, percentile
from vakr.query.history_requests import Plan
from vakr.query.history_views import ResolutionView, SeriesView
from vakr.query.units import DROPS

DROP_METRICS = {
    Metric.IN_DISCARDS: Quality.IN_DISCARDS_UNSUPPORTED | Quality.DISCARDS_DECREASE,
    Metric.OUT_DISCARDS: Quality.OUT_DISCARDS_UNSUPPORTED | Quality.DISCARDS_DECREASE,
}
"""Dropped packets, with the flags about each: they have a unit and words of their own (E.57)."""


def history_of(backend: TelemetryBackend) -> HistoryQuery:
    """Return a backend's ``HistoryQuery`` (every adapter here is a ``HistoryBackend``).

    Args:
        backend: An open telemetry view.

    Returns:
        HistoryQuery: Its history port.

    Raises:
        StorageError: If the backend serves no history reads.
    """
    found = getattr(backend, "history", None)
    if found is None:
        raise StorageError("this telemetry store serves no history graphs", retryable=False)
    return cast(HistoryQuery, found)


@dataclass(frozen=True, slots=True)
class SeriesAsk:
    """One series to read.

    Attributes:
        subject: Interface (interface metrics) or device (ICMP metrics).
        collector: The one collector whose evidence to read.
        metric: The metric.
        label: Legend text without the position.
        interval_s: Effective poll interval, for E.19 gaps.
        scale: Factor applied to values, such as ``100 / capacity``.
        p95: Also work out the 95th percentile of the window (E.72); ``None`` leaves it out.
    """

    subject: UUID
    collector: Collector
    metric: Metric
    label: str
    interval_s: float
    scale: float = 1.0
    p95: PercentileAsk | None = None


def _raw(backend: TelemetryBackend, ask: SeriesAsk, window: TimeWindow, cap: int) -> Series:
    """Read one point per observation through ``ObservationQuery``.

    Args:
        backend: The telemetry view.
        ask: What to read.
        window: The window.
        cap: Point cap.

    Returns:
        Series: The port's series.

    Raises:
        StorageError: If the store cannot be read.
    """
    q, c = backend.query, ask.collector.id
    if ask.metric.observation_type is ObservationType.ICMP:
        return q.icmp_series(DeviceId(ask.subject), c, ask.metric, window, max_points=cap)
    return q.interface_series(InterfaceId(ask.subject), c, ask.metric, window, max_points=cap)


def _bucketed(
    backend: TelemetryBackend, ask: SeriesAsk, window: TimeWindow, how: Plan, cap: int
) -> Series:
    """Read buckets, with the averages of the quarter-hours when a 95th percentile is asked for.

    Args:
        backend: The telemetry view.
        ask: What to read.
        window: The window.
        how: The forced source, if any.
        cap: Point cap.

    Returns:
        Series: The port's series.

    Raises:
        StorageError: If the store cannot be read.
    """
    return history_of(backend).downsampled_series(
        ask.subject, ask.collector.id, ask.metric, window, max_points=cap, source=how.source,
        quarters=ask.p95 is not None,
    )  # fmt: skip


def _with_gaps(series: Series, interval_s: float) -> list[SeriesPoint]:
    """Insert E.19 gap points between points of the native spans only.

    Rollup spans already hold a point for every bucket, gaps included.

    Args:
        series: A raw series.
        interval_s: Effective poll interval.

    Returns:
        list[SeriesPoint]: Points with gap points added, in time order.

    Raises:
        None
    """
    out: list[SeriesPoint] = []
    for span in series.resolutions:
        inside = [p for p in series.points if span.start <= p.timestamp < span.end]
        if span.source is SeriesSource.NATIVE and span.bucket_seconds is None:
            inside, _ = insert_gaps(inside, interval_s)
        out.extend(inside)
    return out


def _own_flags(point: SeriesPoint, metric: Metric) -> SeriesPoint:
    """Take the flags about dropped packets off a point that they do not speak of (E.57 #4).

    Args:
        point: A point of any series.
        metric: The series' metric.

    Returns:
        SeriesPoint: The point; a series of drops keeps the flags of its own counter.

    Raises:
        None
    """
    foreign = DISCARD_FLAGS & ~DROP_METRICS.get(metric, Quality.NONE)
    if not point.quality & foreign:
        return point
    return replace(point, quality=point.quality & ~foreign)


def _drop_gap(points: list[SeriesPoint]) -> str:
    """Choose the words for the gaps of a series of dropped packets (E.57 #14).

    Args:
        points: The points.

    Returns:
        str: That the device has no counter, when a sample says so and none has a count;
        else that no count was stored.

    Raises:
        None
    """
    counted = any(p.value is not None for p in points)
    unsupported = any(p.quality & (DISCARD_FLAGS & ~Quality.DISCARDS_DECREASE) for p in points)
    return NO_DROP_COUNTER_TEXT if unsupported and not counted else DROP_GAP_TEXT


def _newest(series: Series, points: list[SeriesPoint]) -> datetime | None:
    """Tell when the last value among the points was measured (UI-010, invariant 2).

    Args:
        series: The series as it was read.
        points: Its points as they are shown.

    Returns:
        datetime | None: The time of the sample; the start of the value's bucket when the point
        cap cut the newest samples off; ``None`` without a value.

    Raises:
        None
    """
    if series.last_value_at is not None and not series.truncated:
        return series.last_value_at
    return next((p.timestamp for p in reversed(points) if p.value is not None), None)


def read_series(
    backend: TelemetryBackend, ask: SeriesAsk, window: TimeWindow, how: Plan, cap: int
) -> SeriesView:
    """Read one series by plan and build its view.

    Args:
        backend: The telemetry view.
        ask: What to read.
        window: The window.
        how: Raw or bucketed, and the forced source.
        cap: Point cap, 1 to 1,200.

    Returns:
        SeriesView: Points, spans, truncation, gaps, and markers.

    Raises:
        StorageError: If the store cannot be read.
        ValidationError: If the store refuses the request (bad cap, no rollups).
    """
    interval = timedelta(seconds=ask.interval_s)
    if how.raw:
        series = _raw(backend, ask, window, cap)
        quarters = _bucketed(backend, ask, window, how, cap).quarters if ask.p95 else None
        points = _with_gaps(series, ask.interval_s)
        truncated = series.truncated or len(points) > cap
        points = points[:cap]
    else:
        series = _bucketed(backend, ask, window, how, cap)
        quarters = series.quarters
        points, truncated = without_edges(series, interval), series.truncated
        if how.step_s is not None:
            points = without_false_gaps(points, window, ask.interval_s)
    drops = ask.metric in DROP_METRICS
    points = [_own_flags(p, ask.metric) for p in points]
    spans = tuple(
        ResolutionView(s.source.value, s.start, s.end, s.bucket_seconds) for s in series.resolutions
    )
    bucket = timedelta(seconds=max(s.bucket_seconds or 0 for s in series.resolutions))
    return SeriesView(
        metric=ask.metric.value,
        label=f"{ask.label} ({ask.collector.position})",
        collector_id=ask.collector.id,
        position=ask.collector.position,
        points=tuple(point_view(p, ask.scale) for p in points),
        resolutions=spans,
        truncated=truncated,
        gaps=sum(1 for p in points if p.value is None),
        markers=markers(
            points,
            window,
            max(interval, bucket),
            max(quiet_ends(series, interval)) + bucket,
            _drop_gap(points) if drops else GAP_TEXT,
        ),
        unit=DROPS if drops else None,
        newest_at=_newest(series, points),
        interval_seconds=round(ask.interval_s),
        p95=percentile(quarters, window, ask.p95, ask.interval_s, ask.scale)
        if ask.p95 is not None and quarters is not None
        else None,
        partial_steps=partial_steps(points, window, series.resolutions, ask.interval_s)
        if ask.metric.observation_type is ObservationType.INTERFACE
        else None,
    )
