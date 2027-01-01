"""Build an interface graph view: series per position, unit, and reference lines (12.5, 12.6).

Traffic and utilization graphs read ``in_bps``/``out_bps``, packet graphs
``in_pps``/``out_pps``, and error graphs the per-second rates of errors and,
as series of their own, of dropped packets (E.57), from the collector that reads
the device; over the time of a change each of the two has its own line
(``graph_parts``, MPOS-008). Utilization is the same read scaled by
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
    >>> CAPACITY_NOTE.partition(" ")[0]
    'Utilization'
"""

from dataclasses import replace
from datetime import datetime

from vakr.domain.series import Metric, TimeWindow
from vakr.logic.circuit_capacity import DirectionalCapacity
from vakr.ports.telemetry import TelemetryBackend
from vakr.query.graph_lines import BASE, GraphLines
from vakr.query.graph_parts import read_parts, why_none
from vakr.query.history_context import Subject
from vakr.query.history_percentile import percentile_lines
from vakr.query.history_requests import GraphKind, GraphRequest
from vakr.query.history_views import GraphView, ReferenceView, SeriesView, UnitView, WindowView
from vakr.query.interface_capacity import capacity_of, no_capacity_reason
from vakr.query.poll_intervals import IntervalReader, read_intervals
from vakr.query.settings import QuerySettings
from vakr.query.units import BITS, PERCENT, fixed, scaled, si_text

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
    unit = fixed(PERCENT, PERCENT, 1.0) if kind is GraphKind.UTILIZATION else scaled(BASE[kind], [])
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
    return scaled(BASE[kind], values)


def _measured(series: list[SeriesView]) -> bool:
    """Tell whether a collector has a reading.

    Args:
        series: Its series.

    Returns:
        bool: True when a point has a value.

    Raises:
        None
    """
    return any(p.value is not None for s in series for p in s.points)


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
    scales: dict[Metric, float] = {}
    if kind is GraphKind.UTILIZATION and cap is not None:
        scales = {Metric.IN_BPS: 100.0 / cap.inbound.bps, Metric.OUT_BPS: 100.0 / cap.outbound.bps}
    window = TimeWindow(shown.start, shown.end)
    read = GraphLines(backend, subject, kind, request, window, settings, now, intervals, scales)
    parts = read_parts(subject, request.collector_id, settings.local_collector, window,
                       read, _measured)  # fmt: skip
    if not parts:
        return replace(base, available=False, reason=why_none(subject, request.collector_id))
    series = [s for one in parts for s in one]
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
