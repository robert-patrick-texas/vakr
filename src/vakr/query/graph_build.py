"""Build an interface graph view: series per position, unit, and reference lines (12.5, 12.6).

Traffic and utilization graphs read ``in_bps``/``out_bps``, packet graphs
``in_pps``/``out_pps``, and error graphs the per-second rates of errors and,
as series of their own, of dropped packets (E.57), each from every chosen
position separately (MPOS-008). Utilization is the same read scaled by
``100 / capacity``, each direction by its own (RATE-008), and only exists
when the interface has a capacity (E.17 #15: a physical port, a
port-channel, an interface of unknown type, or a capacity that a person
stated); otherwise the view is unavailable with the reason, while its
traffic graph still works. Today's capacity is used for the whole window;
vakr keeps no capacity history yet. The view notes that, and names the
capacity. A traffic graph carries it as a reference line, or as two when the
directions differ (12.6, E.41 decision 16). Both carry the 95th percentile of
the window as lines of their own (``history_percentile``, E.72).

Dependencies:
    vakr.query.history_*: Context, requests, reads, and views.
    vakr.query.interface_capacity, units: Denominator and SI units.

Safety:
    Reads are bounded by the window and the point cap.

Example:
    >>> [m.value for m, _ in METRICS[GraphKind.PACKETS]]
    ['in_pps', 'out_pps']
"""

from dataclasses import replace
from datetime import datetime
from functools import cache, partial

from vakr.domain.series import Metric, TimeWindow
from vakr.logic.circuit_capacity import DirectionalCapacity
from vakr.ports.telemetry import TelemetryBackend
from vakr.query.history_context import Subject, choose_collectors, interval_of
from vakr.query.history_fetch import SeriesAsk, read_series
from vakr.query.history_percentile import PercentileAsk, percentile_lines
from vakr.query.history_requests import GraphKind, GraphRequest, plan_of
from vakr.query.history_views import GraphView, ReferenceView, SeriesView, UnitView, WindowView
from vakr.query.interface_capacity import capacity_of, no_capacity_reason
from vakr.query.poll_intervals import IntervalReader, read_intervals
from vakr.query.settings import QuerySettings
from vakr.query.units import BITS, ERRORS, PACKETS, PERCENT, fixed, scaled, si_text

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

_BASE = {
    GraphKind.TRAFFIC: BITS,
    GraphKind.PACKETS: PACKETS,
    GraphKind.ERRORS: ERRORS,
    GraphKind.UTILIZATION: PERCENT,
}

CAPACITY_NOTE = (
    "Utilization uses today's capacity for the whole window; capacity history is not kept."
)
ERRORS_NOTE = "Error values are per-second rates over each sample; rankings use the raw deltas."
DROPS_NOTE = (
    "Drops are packets the device threw away, often from a full queue. They are not errors."
)


def unavailable_graph(
    subject: Subject,
    kind: GraphKind,
    request: GraphRequest,
    shown: WindowView,
    now: datetime,
    reason: str | None,
) -> GraphView:
    """Return an empty graph view; unavailable when ``reason`` is given.

    Args:
        subject: The interface's inventory.
        kind: Which graph.
        request: The request.
        shown: Window and zone.
        now: When the view was computed (UTC).
        reason: Why the graph cannot be drawn, or ``None`` for an empty, available view.

    Returns:
        GraphView: No series.

    Raises:
        None
    """
    unit = (
        fixed(PERCENT, PERCENT, 1.0) if kind is GraphKind.UTILIZATION else scaled(_BASE[kind], [])
    )
    subject_id = subject.interface.id if subject.interface else subject.device.id
    return GraphView(
        kind.value,
        subject_id,
        subject.name,
        shown,
        request.source.value,
        unit,
        (),
        (),
        False,
        reason is None,
        reason,
        now,
    )


def _references(cap: DirectionalCapacity | None) -> tuple[ReferenceView, ...]:
    """Return the capacity line of a graph, or one for each direction when they differ (12.6).

    Args:
        cap: What each direction is measured against, if known.

    Returns:
        tuple[ReferenceView, ...]: Nothing without a capacity; inbound first.

    Raises:
        None
    """
    if cap is None:
        return ()
    lines = [("capacity_in", "Inbound capacity", cap.inbound),
             ("capacity_out", "Outbound capacity", cap.outbound)]  # fmt: skip
    if cap.inbound == cap.outbound:
        lines = [("capacity", "Capacity", cap.inbound)]
    return tuple(
        ReferenceView(kind, float(c.bps), f"{words} {si_text(c.bps, BITS)} ({c.label})")
        for kind, words, c in lines
    )


def _unit(kind: GraphKind, series: list[SeriesView]) -> UnitView:
    """Choose the graph's display unit from the values and envelope bounds that it is for.

    Args:
        kind: Which graph.
        series: The series.

    Returns:
        UnitView: Shared by every series that names no unit of its own (E.57 #14).

    Raises:
        None
    """
    if kind is GraphKind.UTILIZATION:
        return fixed(PERCENT, PERCENT, 1.0)
    # Drops are in their own base unit: 2,000 of them a second must not make 0.05 errors read 0.
    own = (s for s in series if s.unit is None)
    values = (v for s in own for p in s.points for v in (p.value, p.high))
    return scaled(_BASE[kind], values)


def interface_graph_view(
    backend: TelemetryBackend,
    subject: Subject,
    kind: GraphKind,
    request: GraphRequest,
    shown: WindowView,
    settings: QuerySettings,
    now: datetime,
    intervals: IntervalReader = read_intervals,
) -> GraphView:
    """Read and assemble an interface graph.

    Args:
        backend: The telemetry view.
        subject: The interface's inventory (``interface`` is set).
        kind: Which graph.
        request: The request.
        shown: The resolved window, with its zone.
        settings: Defaults (local collector, default interval).
        now: Reference time (UTC).
        intervals: Reads the poll intervals of a window; the graphs of one answer share it.

    Returns:
        GraphView: The graph, or an unavailable view with the reason.

    Raises:
        StorageError: If the store cannot be read.
        ValidationError: If the store refuses the request (``rollup`` without rollups).
    """
    iface = subject.interface
    base = unavailable_graph(subject, kind, request, shown, now, None)
    cap = capacity_of(iface) if iface is not None else None
    if iface is None or (kind is GraphKind.UTILIZATION and cap is None):
        return replace(
            base, available=False, reason=no_capacity_reason(iface) if iface else "not an interface"
        )
    chosen = choose_collectors(
        subject.collectors, request.collector_id, settings.local_collector, every=False
    )
    if not chosen:
        return replace(base, available=False, reason="no such collector")
    scales: dict[Metric, float] = {}
    if kind is GraphKind.UTILIZATION and cap is not None:
        scales = {Metric.IN_BPS: 100.0 / cap.inbound.bps, Metric.OUT_BPS: 100.0 / cap.outbound.bps}
    window = TimeWindow(shown.start, shown.end)
    horizon, rollups = backend.retention.native_horizon(), backend.capabilities.rollups
    wanted = request.percentiles and kind in WITH_P95
    p95 = PercentileAsk(now, _BASE[kind]) if wanted else None
    series: list[SeriesView] = []
    for c in chosen:
        interval = interval_of(backend, subject.device, c, settings, now)
        how = plan_of(request, window, interval, horizon=horizon, rollups=rollups)
        every = cache(partial(intervals, backend, subject.device.id, c.id, window, interval))
        for metric, label in METRICS[kind]:
            ask = SeriesAsk(iface.id, c, metric, label, interval, every, scales.get(metric, 1.0),
                            p95)  # fmt: skip
            series.append(read_series(backend, ask, window, how, request.max_points))
    lines = _references(cap)
    notes = {GraphKind.UTILIZATION: (*(f"{r.label}." for r in lines), CAPACITY_NOTE),
             GraphKind.ERRORS: (ERRORS_NOTE, DROPS_NOTE)}  # fmt: skip
    return replace(
        base,
        unit=_unit(kind, series),
        series=tuple(series),
        references=(
            *(lines if kind is GraphKind.TRAFFIC else ()),
            *percentile_lines(series),
        ),
        truncated=any(s.truncated for s in series),
        notes=notes.get(kind, ()),
    )
