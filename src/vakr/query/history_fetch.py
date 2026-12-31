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

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import cast
from uuid import UUID

from vakr.domain.catalog import Collector
from vakr.domain.enums import ObservationType
from vakr.domain.errors import StorageError
from vakr.domain.ids import DeviceId, InterfaceId
from vakr.domain.quality import DISCARD_FLAGS, Quality
from vakr.domain.series import Metric, Series, SeriesPoint, TimeWindow
from vakr.ports.telemetry import TelemetryBackend
from vakr.ports.telemetry.history import HistoryQuery
from vakr.query.history_ends import quiet_ends
from vakr.query.history_gaps import with_gaps
from vakr.query.history_markers import (
    DROP_GAP_TEXT,
    GAP_TEXT,
    NO_DROP_COUNTER_TEXT,
    markers,
    point_view,
)
from vakr.query.history_parts import partial_steps
from vakr.query.history_percentile import PercentileAsk, percentile
from vakr.query.history_requests import Plan
from vakr.query.history_views import ResolutionView, SeriesView
from vakr.query.poll_intervals import PollIntervals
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
        interval_s: Newest effective poll interval, for E.19 gaps.
        intervals: Reads the intervals of the window; asked only where a sample seems missing.
        scale: Factor applied to values, such as ``100 / capacity``.
        p95: Also work out the 95th percentile of the window (E.72); ``None`` leaves it out.
    """

    subject: UUID
    collector: Collector
    metric: Metric
    label: str
    interval_s: float
    intervals: Callable[[], PollIntervals]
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
    if not point.quality:  # most points have no flag
        return point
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
    raw, series = how.raw, _raw(backend, ask, window, cap) if how.raw else None
    if series is None or series.truncated:
        # A raw series is cut when polls came more often than now, and it loses the newest ones.
        raw, series = False, _bucketed(backend, ask, window, how, cap)
    whole = _bucketed(backend, ask, window, how, cap) if raw and ask.p95 else series
    points, every = with_gaps(series, ask.interval_s, ask.intervals, raw=raw)
    truncated = series.truncated or (raw and len(points) > cap)
    points = points[:cap] if raw else points
    drops = ask.metric in DROP_METRICS
    points = [_own_flags(p, ask.metric) for p in points]
    spans = tuple(
        ResolutionView(s.source.value, s.start, s.end, s.bucket_seconds) for s in series.resolutions
    )
    bucket = timedelta(seconds=max(s.bucket_seconds or 0 for s in series.resolutions))
    head, tail = quiet_ends(series, every)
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
            max(timedelta(seconds=ask.interval_s), bucket),
            (head + bucket, tail + bucket),
            _drop_gap(points) if drops else GAP_TEXT,
        ),
        unit=DROPS if drops else None,
        newest_at=_newest(series, points),
        interval_seconds=round(ask.interval_s),
        longest_interval_seconds=round(every.longest),
        p95=percentile(whole.quarters, window, ask.p95, ask.interval_s, ask.scale)
        if ask.p95 is not None and whole.quarters is not None
        else None,
        partial_steps=partial_steps(points, window, series.resolutions, ask.interval_s)
        if ask.metric.observation_type is ObservationType.INTERFACE
        else None,
    )
