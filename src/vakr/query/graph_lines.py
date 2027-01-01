"""One collector's series of one interface graph, over the window or a part of it (12.5, E.87 #4).

The metrics of each graph, the base unit, and the read. Each part of a window that two
collectors share is read with the step of the whole window, so the lines and a sum of several
interfaces keep one time grid. The store may give a part that is shorter than a step a finer
one, and a sum puts that into the step of the others.

Dependencies:
    vakr.query.history_*: The requests, the plan, and the reads.

Safety:
    Reads are bounded by the window and the point cap.

Example:
    >>> [m.value for m, _ in METRICS[GraphKind.PACKETS]]
    ['in_pps', 'out_pps']
"""

from dataclasses import dataclass, field
from datetime import datetime
from functools import cache, partial

from vakr.domain.catalog import Collector
from vakr.domain.downsampling import cap_for, ladder_width
from vakr.domain.series import Metric, TimeWindow
from vakr.ports.telemetry import TelemetryBackend
from vakr.query.history_context import Subject, interval_of
from vakr.query.history_fetch import SeriesAsk, read_series
from vakr.query.history_percentile import PercentileAsk
from vakr.query.history_requests import GraphKind, GraphRequest, plan_of
from vakr.query.history_views import SeriesView
from vakr.query.poll_intervals import IntervalReader
from vakr.query.settings import QuerySettings
from vakr.query.units import BITS, ERRORS, PACKETS, PERCENT

METRICS: dict[GraphKind, tuple[tuple[Metric, str], ...]] = {
    GraphKind.TRAFFIC: ((Metric.IN_BPS, "Inbound"), (Metric.OUT_BPS, "Outbound")),
    GraphKind.UTILIZATION: ((Metric.IN_BPS, "Inbound"), (Metric.OUT_BPS, "Outbound")),
    GraphKind.PACKETS: ((Metric.IN_PPS, "Inbound"), (Metric.OUT_PPS, "Outbound")),
    GraphKind.ERRORS: (
        (Metric.IN_ERRORS, "Input errors"),
        (Metric.OUT_ERRORS, "Output errors"),
        (Metric.IN_DISCARDS, "Input drops"),
        (Metric.OUT_DISCARDS, "Output drops"),
    ),
}
"""Metrics and legend words per graph kind, inbound first; drops never add to errors (E.57)."""

WITH_P95 = frozenset({GraphKind.TRAFFIC, GraphKind.UTILIZATION})
"""Graphs with the 95th percentile of the window: the rate, and its share of the capacity (E.72)."""

BASE = {
    GraphKind.TRAFFIC: BITS,
    GraphKind.PACKETS: PACKETS,
    GraphKind.ERRORS: ERRORS,
    GraphKind.UTILIZATION: PERCENT,
}
"""The base unit of each graph."""


@dataclass(slots=True)
class GraphLines:
    """Reads the series of one collector of one graph.

    Attributes:
        backend: The telemetry view.
        subject: The interface's inventory.
        kind: Which graph.
        request: The request.
        window: The whole window; it decides the step of every part.
        settings: Defaults.
        now: Reference time (UTC).
        intervals: Reads the poll intervals of a window.
        scales: The factor of each metric that has one.
        step_s: Seconds of a step.
        tiers: The native horizon, and whether the store keeps rollups.
    """

    backend: TelemetryBackend
    subject: Subject
    kind: GraphKind
    request: GraphRequest
    window: TimeWindow
    settings: QuerySettings
    now: datetime
    intervals: IntervalReader
    scales: dict[Metric, float]
    step_s: int = field(init=False)
    tiers: tuple[datetime | None, bool] = field(init=False)

    def __post_init__(self) -> None:
        """Work out what every collector's series shares.

        Args:
            None

        Returns:
            None

        Raises:
            StorageError: If the store cannot be read.
        """
        seconds = self.window.duration.total_seconds()
        self.step_s = self.request.step_s or ladder_width(seconds, self.request.max_points)
        backend = self.backend
        self.tiers = backend.retention.native_horizon(), backend.capabilities.rollups

    def __call__(self, collector: Collector, part: TimeWindow) -> list[SeriesView]:
        """Read one collector's series over the window or a part of it.

        Args:
            collector: The collector.
            part: The time in which its figures count.

        Returns:
            list[SeriesView]: One for each metric of the graph.

        Raises:
            StorageError: If the store cannot be read.
            ValidationError: If the store refuses the request (``rollup`` without rollups).
        """
        backend, device, request = self.backend, self.subject.device, self.request
        horizon, rollups = self.tiers
        interval = interval_of(backend, device, collector, self.settings, self.now)
        how = plan_of(request, self.window, interval, horizon=horizon, rollups=rollups)
        cap = request.max_points
        if part != self.window and not how.raw:  # the store takes the step from the cap
            cap = min(cap, cap_for(part.duration.total_seconds(), self.step_s))
        every = cache(partial(self.intervals, backend, device.id, collector.id, part, interval))
        wanted = request.percentiles and self.kind in WITH_P95
        p95 = PercentileAsk(self.now, BASE[self.kind]) if wanted else None
        port = self.subject.interface
        return [
            read_series(backend, SeriesAsk(port.id, collector, metric, label, interval, every,
                                           self.scales.get(metric, 1.0), p95), part, how, cap)
            for metric, label in METRICS[self.kind] if port is not None
        ]  # fmt: skip
