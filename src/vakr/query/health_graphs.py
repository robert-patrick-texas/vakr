"""Graphs of the collectors' own measures for the Health page (OBS-001, OBS-007, E.45 #41).

Each health report is one point of each measure: the collector's CPU
against the host's, the collector's memory against the host's, event-loop
lag, polls late and missed, and spool use. A range of 1 h draws every
report; a longer one draws at most ``MAX_POINTS`` buckets a series, each
with its mean, minimum, and maximum. A stretch with no report longer than
``HEALTH_SILENCE_US`` is a gap (a ``None`` point), and a measure a
report lacks is missing: neither is ever drawn as zero (invariant 1).
Each collector keeps its own series (MPOS-008).

Dependencies:
    math, dataclasses: Means and records.
    vakr.query.history_views: The graph view the web UI already draws.

Safety:
    Pure computation over reports the caller read.

Example:
    >>> bucket_seconds(3_600), bucket_seconds(86_400), bucket_seconds(604_800)
    (None, 120, 840)
"""

import math
from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from vakr.domain.catalog import Collector
from vakr.domain.observations import CollectorHealthObservation
from vakr.domain.timestamps import from_epoch_us, to_epoch_us
from vakr.query.acceptance_limits import HEALTH_SILENCE_US
from vakr.query.history_views import (
    GraphView,
    PointView,
    ReferenceView,
    ResolutionView,
    SeriesView,
    UnitView,
    WindowView,
)

RANGES = {"1h": 3_600, "24h": 86_400, "7d": 604_800}
"""The Health page's ranges, in seconds (E.45 #41)."""
MAX_POINTS = 720
"""Points a series holds at most; a range of 1 h at one report a minute holds 60."""
NATIVE_MAX_S = 3_600
"""The longest range drawn one point per report."""
REPORT_S = 60
"""A collector writes its health at least this often (OBS-001)."""

_GRAPHS: tuple[tuple[str, UnitView, tuple[tuple[str, str], ...]], ...] = (
    ("cpu", UnitView("%", "%", 1.0), (("process_cpu_pct", "Collector"), ("host_cpu_pct", "Host"))),
    ("memory", UnitView("B", "MiB", 1_048_576.0),
     (("process_rss_bytes", "Collector"), ("host_memory_used_bytes", "Host"))),
    ("lag", UnitView("us", "ms", 1_000.0), (("event_loop_lag_us", "Event-loop lag"),)),
    ("polls", UnitView("polls", "polls", 1.0),
     (("polls_late", "Late"), ("polls_missed", "Missed"))),
    ("spool", UnitView("%", "%", 1.0), (("spool_used_pct", "Spool use"),)),
)  # fmt: skip
"""Each graph: its kind, unit, and ``(attribute, label)`` of each measure."""

type Reports = Sequence[CollectorHealthObservation]


def bucket_seconds(span_s: int) -> int | None:
    """Return the bucket width of a range, or ``None`` for one point per report.

    Args:
        span_s: The range in seconds.

    Returns:
        int | None: Whole minutes wide enough for ``MAX_POINTS`` buckets.

    Raises:
        None
    """
    if span_s <= NATIVE_MAX_S:
        return None
    return math.ceil(span_s / MAX_POINTS / 60) * 60


def _native(reports: Reports, attr: str) -> list[PointView]:
    """Return one point a report, with a gap point inside each silence.

    Args:
        reports: One collector's reports, oldest first.
        attr: The measure.

    Returns:
        list[PointView]: Points; ``None`` where a report lacks it or none came.

    Raises:
        None
    """
    points: list[PointView] = []
    last: int | None = None
    for r in reports:
        at = to_epoch_us(r.timestamp)
        if last is not None and at - last > HEALTH_SILENCE_US:
            points.append(PointView(from_epoch_us(last + HEALTH_SILENCE_US // 2), None))
        value = getattr(r, attr)
        points.append(PointView(r.timestamp, None if value is None else float(value)))
        last = at
    return points


def _bucketed(reports: Reports, attr: str, start_us: int, end_us: int, width_s: int
              ) -> list[PointView]:  # fmt: skip
    """Return one point a bucket: the mean, with the minimum and the maximum.

    Args:
        reports: One collector's reports, oldest first.
        attr: The measure.
        start_us: Window start.
        end_us: Window end.
        width_s: Bucket width.

    Returns:
        list[PointView]: A point for every bucket; ``None`` for a bucket with no value.

    Raises:
        None
    """
    width = width_s * 1_000_000
    values: list[list[float]] = [[] for _ in range(max(1, -(-(end_us - start_us) // width)))]
    for r in reports:
        i, value = (to_epoch_us(r.timestamp) - start_us) // width, getattr(r, attr)
        if value is not None and 0 <= i < len(values):
            values[i].append(float(value))
    return [
        PointView(from_epoch_us(start_us + i * width), math.fsum(v) / len(v), min(v), max(v))
        if v else PointView(from_epoch_us(start_us + i * width), None)
        for i, v in enumerate(values)
    ]  # fmt: skip


def _series(collector: Collector, reports: Reports, attr: str, label: str, window: WindowView,
            width_s: int | None) -> SeriesView:  # fmt: skip
    """Build one measure's series for one collector.

    Args:
        collector: The collector.
        reports: Its reports, oldest first.
        attr: The measure.
        label: Legend text before the position.
        window: The window.
        width_s: Bucket width, or ``None`` for one point per report.

    Returns:
        SeriesView: The series.

    Raises:
        None
    """
    start, end = to_epoch_us(window.start), to_epoch_us(window.end)
    points = (_native(reports, attr) if width_s is None
              else _bucketed(reports, attr, start, end, width_s))  # fmt: skip
    resolution = ResolutionView("native", window.start, window.end, width_s)
    newest = max((r.timestamp for r in reports if getattr(r, attr) is not None), default=None)
    return SeriesView(attr, f"{label} ({collector.position})", collector.id, collector.position,
                      tuple(points), (resolution,), False,
                      sum(p.value is None for p in points), (),
                      newest_at=newest, interval_seconds=REPORT_S)  # fmt: skip


def health_graphs(found: Sequence[tuple[Collector, Reports]], window: WindowView,
                  now: datetime) -> tuple[GraphView, ...]:  # fmt: skip
    """Build the Health page's graphs from each collector's reports.

    Args:
        found: Each collector with its reports in the window, oldest first.
        window: The window and the master time zone.
        now: When the view is computed.

    Returns:
        tuple[GraphView, ...]: CPU, memory, lag, polls, and spool, in that order.

    Raises:
        None
    """
    span = int((window.end - window.start) / timedelta(seconds=1))
    width = bucket_seconds(span)
    graphs = []
    for kind, unit, measures in _GRAPHS:
        series = tuple(_series(c, r, attr, label, window, width)
                       for c, r in found for attr, label in measures)  # fmt: skip
        graphs.append(GraphView(kind, UUID(int=0), "vakr", window, "native", unit, series,
                                _references(kind, found), False, True, None, now))  # fmt: skip
    return tuple(graphs)


def _references(kind: str, found: Sequence[tuple[Collector, Reports]]) -> tuple[ReferenceView, ...]:
    """Return the host's memory as the memory graph's top line, from the newest report.

    Args:
        kind: The graph.
        found: Each collector with its reports.

    Returns:
        tuple[ReferenceView, ...]: One line for each collector whose host told its memory.

    Raises:
        None
    """
    if kind != "memory":
        return ()
    lines = []
    for collector, reports in found:
        total = next((r.host_memory_total_bytes for r in reversed(reports)
                      if r.host_memory_total_bytes is not None), None)  # fmt: skip
        if total is not None:
            label = f"Host memory ({collector.position}) {total / 1_073_741_824:.1f} GiB"
            lines.append(ReferenceView("capacity", float(total), label))
    return tuple(lines)
